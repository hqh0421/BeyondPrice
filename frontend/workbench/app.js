
(()=>{'use strict';
const $=q=>document.querySelector(q);
const E=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const p={search:'M16 16l5 5M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0',rail:'M3 4h18v16H3zM9 4v16',plus:'M12 5v14M5 12h14',msg:'M21 11.6c0 4.3-3.9 7.4-8.8 7.4H6l-3 2V8.5C3 5.4 6.6 3 11 3c5.7 0 10 3.2 10 8.6ZM7 9h9m-9 5h6',file:'M6 3h9l4 4v14H6zM14 3v5h5M9 12h7m-7 4h7',layers:'M3 8l9-5 9 5-9 5-9-5ZM3 12l9 5 9-5M3 16l9 5 9-5',up:'M12 19V5m-6 6 6-6 6 6',stop:'M6 6h12v12H6z',chev:'M9 6l6 6-6 6',close:'m6 6 12 12M6 18 18 6',check:'m5 12 4 4 10-10',clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2',note:'M8 6h11v15H5V6h3m0 0V3h8v3M8 11h8m-8 4h8',external:'M12 5h7v7m0-7-9 9M7 6H5v13h13v-2',arrow:'M5 12h14m-5-5 5 5-5 5'};
const icon=(n,w=16)=>`<svg viewBox="0 0 24 24" width="${w}" height="${w}" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true"><path d="${p[n]}"/></svg>`;
const btn=(a,label,v,cls='',i='')=>`<button type="button" class="${cls}" data-action="${a}" ${v===undefined?'':'data-v="'+E(v)+'"'}>${i?icon(i):''}${label}</button>`;
const assets=[
 {id:'BP01',name:'砚川精工',market:'A 股',type:'精密制造',code:'BP01',price:'42.68',unit:'CNY',change:'+1.36%',last:'11-06 15:00',stamp:'2026-11-06 15:00 北京时间',first:'这家公司赚了钱，回款跟得上吗？',
  fact:'前三季度归母净利润 8.40 亿元，同比增加 18.6%；经营现金流 5.38 亿元，同比下降 9.2%。用经营现金流除以归母净利润，粗略比值约为 64%。这个比值不能等同于实际回款率。',
  counter:'应收账款同比增加 31%，与回款变慢一致，但不能据此认定坏账。也可能只是客户验收推迟，需看账龄和期后实际回款。',
  next:'等年报披露后，核对经营现金流是否覆盖全年净利润，并对照应收账款账龄和期后回款。',
  refs:[{name:'模拟三季报',loc:'第 3 页 · 主要会计数据',when:'2026-10-28 18:00 北京时间',text:'2026 年前三季度归属于母公司股东的净利润 8.40 亿元，同比增长 18.6%。经营活动产生的现金流量净额 5.38 亿元，同比减少 9.2%。'},
  {name:'模拟财务附注',loc:'第 17 页 · 应收账款',when:'2026-10-28 18:00 北京时间',text:'期末应收账款 19.80 亿元，同比增加 31.0%。部分项目因验收周期延长，期末尚未完成回款；未提供期后回款明细。'}],
  metrics:[['归母净利润','8.40 亿元'],['经营现金流','5.38 亿元'],['现金流 / 归母净利润','约 64%']],range:[35,42.68]},
 {id:'BTC',name:'比特币',market:'加密货币',type:'现货 / 永续',code:'BTC / USD',price:'78,420',unit:'USD',change:'−1.08%',last:'11-06 15:00',stamp:'2026-11-06 15:00 北京时间 / 07:00 UTC',first:'比特币合约比现货贵，是买现货的人变多了吗？',
  fact:'同一合成市场、同一时间点，现货中间价为 $78,420、永续标记价为 $78,514。相差 $94，约为现货中间价的 0.12%。这不是可成交价差。',
  counter:'现货 24 小时量下降 8.4%，资金费率仍为正。永续溢价可能主要反映合约端需求，不能证明现货买盘变强。',
  next:'下一次对照同一场所的现货量、永续标记价和资金费率。不要用跨场所报价补同场所缺项。',
  refs:[{name:'模拟市场 A · 价格快照',loc:'BTC/USD · 现货中间价与永续标记价',when:'2026-11-06 07:00 UTC / 15:00 北京时间',text:'现货中间价 78,420 美元；永续合约标记价 78,514 美元。两者取同一合成市场、同一时点。'},
  {name:'模拟市场 A · 量与费率',loc:'滚动 24 小时现货成交与最近一期资金费率',when:'2026-11-06 07:00 UTC / 15:00 北京时间',text:'现货 24 小时成交量 1,206 BTC，环比下降 8.4%。永续最近一期资金费率 +0.010%（每 8 小时）。'}],
  metrics:[['现货中间价','$78,420'],['永续标记价','$78,514'],['资金费率 / 8h','+0.010%']],range:[67300,78420]},
 {id:'BP05',name:'云栈物流',market:'A 股',type:'缺资料样本',code:'BP05',price:'—',unit:'CNY',change:'—',last:'无快照',stamp:'无可用快照',first:'我能判断这家公司的现金流吗？',empty:true,refs:[],metrics:[]}
];
const asset=id=>assets.find(x=>x.id===id)||assets[0], now=()=>asset(s.asset);
const q=(a,n)=>[a.first,'原文哪里能看？','还有别的可能吗？','接下来要看什么？'][n];
const modes=[['scope','确认标的和快照'],['evidence','核对两条样本证据'],['answer','整理回答与反例']];
let store={threads:[],reviews:[]},persist=true;
const KEY='beyondprice.workbench-v1.v1';
try{const x=JSON.parse(localStorage.getItem(KEY));if(x&&Array.isArray(x.threads)&&Array.isArray(x.reviews))store=x;}catch{persist=false;}
function persistNow(){try{localStorage.setItem(KEY,JSON.stringify(store));return true;}catch{persist=false;return false;}}
if(!Array.isArray(store.deletedThreads))store.deletedThreads=[];
let counter=0;
function uid(){return Date.now().toString(36)+'-'+(++counter);}
function seed(a){return {id:'sample-'+a.id,asset:a.id,seed:true,title:a.id==='BTC'?'现货量与合约溢价':'利润与现金流核对',log:[{by:'user',text:a.first},{by:'agent',topic:'fact',id:'answer-'+a.id}]};}
for(const a of assets.slice(0,2))if(!store.deletedThreads.includes('sample-'+a.id)&&!store.threads.some(t=>t.id==='sample-'+a.id))store.threads.push(seed(a));
const s={mode:'b',tier:store.tier==='desk'?'desk':'learn',page:'chat',asset:store.prefs?.market==='crypto'?'BTC':'BP01',active:Object.fromEntries(assets.map(a=>[a.id,store.threads.find(t=>t.asset===a.id&&!t.archived)?.id??null])),draft:'',inspector:'run',range:[0,1,2].includes(store.prefs?.range)?store.prefs.range:2,railMarket:store.prefs?.market==='crypto'?'crypto':'stock',railFold:false,railMobile:false,metric:'price',jobs:null,focus:null,stageLast:false};
const localApi=window.BP_LOCAL_RESEARCH, localViews=new Map();
let localMode=null;
const active=()=>store.threads.find(x=>x.id===s.active[s.asset])||null;
const idOf=()=>active()?.id;
function title(t){return t?.title||'新对话';}
function focusInput(){const t=$('#ask');if(t)t.focus({preventScroll:true});}
function appendDraft(text){if(!text)return;if(active()?.archived){toast('已归档会话只读，恢复后可续问。');return;}wb.closePicker();if(!s.draft.trim())s.draft=text;else if(!s.draft.split('\n').includes(text))s.draft+='\n'+text;render();focusInput();}
let toastTimer;
function toast(text){const n=$('#status');n.textContent=text;n.classList.add('live');clearTimeout(toastTimer);toastTimer=setTimeout(()=>n.classList.remove('live'),2300);}
const clock=a=>`<span class="time">${icon('clock',13)} ${E(a.stamp)}</span>`;
function setMarket(id){
 const a=asset(id);if(!wb.switchAsset(a.id))return false;
 if(a.id!==s.asset){s.asset=a.id;s.metric='price';}s.railMarket=a.id==='BTC'?'crypto':'stock';
 if(!Object.hasOwn(s.active,a.id))s.active[a.id]=store.threads.find(t=>t.asset===a.id&&!t.archived)?.id??null;
 render();return true;
}

function header(){pview.sync();}
function factLinks(a){
 let rich=E(a.fact),bs=a.id==='BTC'?[[0,'$78,420'],[1,'$78,514'],[2,'0.12%']]:[[0,'8.40 亿元'],[1,'5.38 亿元'],[2,'64%']];
 for(const [i,label] of bs)rich=rich.replace(label,()=>btn('previewdata',label,i,'linked-number'));
 return rich;
}
function counterLinks(a){
 const label=a.id==='BTC'?'8.4%':'31%',n=a.id==='BTC'?3:3;
 return E(a.counter).replace(label,()=>btn('previewdata',label,n,'linked-number'));
}
const statusText=(topic)=>({local:'本机规则（合成样本）','local-pending':'本机任务','local-refused':'不同资料口径',fact:'样本回答',source:'证据摘录',wrongscope:'引用对象不匹配','replay-ref':'冻结回测样本','report-ref':'样例报告',concept:'白话释义',counter:'核查另一种解释',follow:'待复盘',empty:'资料不足',unknown:'不在演示范围',stop:'已停止'}[topic]||'样本回答');
function turnBody(m,a){
 if(m.topic==='local'){
  if(localViews.get(m.id)?.error)return '<p>'+E(localViews.get(m.id).error)+'</p>'+btn('local-report-retry','重读原报告',m.id,'outline');
  return localApi?.markup(localViews.get(m.id),m.id)||'<p>没有本机报告。</p>';
 }
 if(m.topic==='local-pending'){
  const stopped=m.manual?'本机任务未接回，未显示为已停止。':'按原编号等待本机回执，不重复运行。';
  return '<p>'+E(stopped)+'</p>'+(m.manual?btn('local-retry','接回原任务',m.id,'outline'):'');
 }
 if(m.topic==='local-refused')return '<p>固定研报、回测等引用属于原型样本，不能混到本机规则报告。本轮没有运行。可移除引用后再提问，或切回样本回放。</p>';
 const rich=wb.reply(m,a);if(rich)return rich;
 if(m.topic==='stop')return '<p>本轮已停止，没有产出回答或保存研究结论。</p>';
 if(m.topic==='empty')return '<h2>资料不足，先不下结论</h2><p>云栈物流没有可核对的行情或财报。样例不会拿其他标的的数字填补。你可以切回砚川精工或 BTC 继续体验。</p>';
 if(m.topic==='unknown')return '<h2>当前样例无法回答这个问题</h2><p>我没有连到模型或行情，无法推测你未提供的数据，也不能下单、预测回报或查询账户。可试下方的取证、反例和复盘问题。</p>';
 const cite=i=>`<button type="button" class="cite" data-action="cite" data-v="${i}" aria-label="核对原文 ${i+1}">${i+1}</button>`;
 if(m.topic==='source')return `<h2>两条原文，口径不同</h2><div class="trace-rows">${a.refs.map((r,i)=>`<div><strong>${r.name} ${cite(i)}</strong><p>${r.loc}<br>${r.when}</p></div>`).join('')}</div>`;
 if(m.topic==='counter')return `<h2>还有别的解释</h2><p>${counterLinks(a)} ${cite(1)}</p><div class="findings"><p><strong>已有依据</strong>　${factLinks(a)} ${cite(0)}</p><p><strong>待补材料</strong>　${a.next}</p></div>`;
 if(m.topic==='concept')return a.id==='BTC'?'<h2>资金费率是什么？</h2><p>它是永续合约的多头和空头定期互相支付的资金，不是现货成交量。当前样本为正，表示多头向空头支付，不能单凭它判断价格方向。</p><p><strong>怎么用：</strong>把它和同一市场、同一时点的现货量一起看。</p>':'<h2>经营现金流是什么？</h2><p>简单说，是企业做日常生意实际收到的钱，减去日常经营实际付出去的钱。先发货后收款时，账面可能已经记了收入，现金还没进来。</p><p><strong>接下来怎么核对：</strong>看客户之后是不是真的打了款，并区分回款是暂时拖延，还是收款越来越困难。</p>';
 if(m.topic==='follow')return `<h2>下次核对这两件事</h2><p>${a.next} ${cite(1)}</p><p class="sub">这只是复盘条件，不是交易提醒。可以保存到此候选页面的本地复盘清单。</p>`;
 return `<h2>${a.id==='BTC'?'永续偏强，不能证明现货买盘变强':'利润涨了，但经营现金流反而少了'}</h2>
 <div class="plain-findings"><p><strong>发生了什么</strong>${factLinks(a)} ${cite(0)}</p><p><strong>还有什么不确定</strong>${counterLinks(a)} ${cite(1)}</p><p><strong>接下来关注什么</strong>${a.next}</p></div><div class="concept-link">${btn('concept',a.id==='BTC'?'资金费率是什么意思？':'什么是经营现金流？',undefined,'plain')}</div>`;
}
function thread(){
 const a=now(),t=active(),history=t?.log||[];
 if(!history.length)return `<div class="welcome"><div class="welcome-icon">${icon('msg',24)}</div><h2>研究 ${a.name}</h2><p>问一个关于当前快照的问题，或先试下方建议。回答会讲清发生了什么、还有什么不确定、接下来该核对什么。</p>${a.empty?'<span class="pill warn">无资料演示</span>':''}</div>`;
 return history.map((m)=>{
 if(m.by==='user')return `<article class="turn user"><div class="question-block"><div class="user-text">${E(m.text)}</div>${wb.pinned(m.refs)}</div></article>`;
 const followable=['fact','source','counter','follow','replay-ref','report-ref'].includes(m.topic);
 return `<article class="turn agent" data-answer="${E(m.id)}"><header><img src="/workbench/brand/mark-mono.svg" alt="" width="20" height="20"><b>研究员</b><span class="pill ${m.topic==='empty'||m.topic==='unknown'?'warn':''}">${statusText(m.topic)}</span></header>
 <div class="response">${turnBody(m,a)}</div>${followable?`<div class="answer-actions">${btn('draft','看另一种解释',2,'plain','arrow')}${btn('draft','下次怎么核对',3,'plain','arrow')}${btn('previewreport','打开研报',-1,'plain','file')}${btn('review','存复盘',m.id,'plain','note')}</div>`:''}</article>`;
 }).join('');
}
function composer(){
 if(active()?.archived)return '<div class="composer archive-readonly"><div><strong>这条会话已归档</strong><small>仍可查看正文和引用。恢复后可继续提问，草稿不会丢失。</small></div>'+btn('sessionrestorehere','恢复并继续',active().id,'outline','msg')+'</div>';
 const a=now(),disabled=s.jobs?' disabled':'',j=s.jobs,owned=!!j&&idOf()===j.thread;
 return `<div class="composer">${wb.composerAddon()}${localApi?.supports(a)?`<div class="answer-actions">${btn('local-mode',localMode===a.id?'本机规则已开 · 切回样本':'本机规则 · '+E(localApi.recommendation(a)),undefined,'plain','layers')}<small>与原型研报分开；截止 ${E(localApi.cutoff(a))}，不读取外部资料。</small></div>`:''}<div class="suggestions" aria-label="建议问题">${(a.empty?[0]:active()?.log.length?[1,2,3]:[0,1,2]).map(i=>btn('draft',q(a,i),i,'chip')).join('')}${!a.empty?btn('asset','试试资料不足', 'BP05','chip miss'):''}</div>
 <div class="entry"><textarea id="ask" rows="1" maxlength="500" aria-label="输入研究问题" placeholder="关于 ${a.name}，你想核对什么？">${E(s.draft)}</textarea>
 ${owned?'<button data-action="stop" type="button" class="send stop" aria-label="停止回答" title="停止回答">'+icon('stop',15)+'</button>':'<button data-action="send" type="button" class="send" aria-label="发送问题" title="发送问题"'+disabled+(s.draft.trim()?'':' disabled')+'>'+icon('up',19)+'</button>'}</div>
 <footer><span>Enter 发送　Shift+Enter 换行</span><span>只读样本，不接账户或交易</span></footer></div>`;
}
function titleRow(a){
 return `<header class="chat-title"><div><div class="eyebrow">${a.market} / ${a.type}</div><h1>${a.name}<span>${a.code}</span></h1></div><div class="context-controls">${manager.opener()}${clock(a)}${btn('dialog','运行与来源','context','plain','layers')}${s.tier==='desk'?btn('new','新对话',undefined,'outline','plus'):''}</div></header>`;
}
const pillRun=(job,t)=>job?(job.local?localApi.status(job.local):'模拟运行中'):t?.log.at(-1)?.topic==='stop'?'已停止':t?.log.some(x=>x.by==='agent')?'已完成':'等待提问';
function runView(){
 const a=now(),t=active(),j=s.jobs?.thread===t?.id?s.jobs:null;
 const last=t?.log.at(-1)?.topic;
 const status=pillRun(j,t);
 const steps=a.empty?[['scope','检查快照可用性'],['evidence','未找到资料'],['answer','未生成结论']]:modes;
 if(j?.local||last==='local'||last==='local-pending'){
  const message=j?.local||t?.log.at(-1);
  return '<div class="pane-heading"><h2>本机任务</h2><span class="pill">'+E(localApi.status(message))+'</span></div><p class="sub">本机规则执行；不调用生成模型或外部数据。</p>'+
   (message.runId?'<p>研究号 '+E(message.runId)+'</p>':'')+(message.jobId?'<p>任务号 '+E(message.jobId)+'</p>':'')+(j?btn('stop','停止本轮',undefined,'outline','stop'):'');
 }
 const progress=j?j.i:(last==='stop'?-1:status==='已完成'?3:-1);
 return `<div class="pane-heading"><div><span class="eyebrow">Execution</span><h2>本轮运行</h2></div><span class="pill ${j?'ongoing':''}">${status}</span></div>
 <ol class="timeline">${steps.map(([k,label],i)=>`<li class="${progress===i?'active':''}"><span class="round">${progress>i?icon('check',12):String(i+1).padStart(2,'0')}</span><div><b>${label}</b><small>${progress>i?(a.empty&&i>0?'资料不足':'已完成'):progress===i?'进行中':'未运行'}</small></div></li>`).join('')}</ol>
 <p class="sub hint">仅展示可核对的执行阶段，不展示模型思维过程。运行不会发起外部调用。</p>
 ${j?btn('stop','停止本轮',undefined,'outline','stop'):''}`;
}
function sources(){
 const a=now();
 return `<div class="pane-heading"><div><span class="eyebrow">Evidence</span><h2>${s.mode==='b'?'当前资料':'证据来源'}</h2></div><span class="pill">${a.refs.length} 条</span></div>
 ${a.refs.length?a.refs.map((r,i)=>`<button type="button" class="source" data-action="cite" data-v="${i}"><span class="ref-num">0${i+1}</span><span><b>${r.name}</b><small>${r.loc}</small></span>${icon('chev',13)}</button>`).join(''):'<p class="sub hint">没有可引用的资料，不能核对原文。</p>'}
 <div class="source-time">样本快照<br>${a.stamp}</div>`;
}
function contextBar(){
 const a=now();
 return `<div class="contextbar"><b>${a.market}</b><span aria-hidden="true">/</span><span>${a.name}</span><span class="scope-code">${a.code}</span>${a.empty?'<span class="pill">缺资料</span>':''}</div>`;
}
function timeSeries(a,perp=false){
 if(a.empty)return [];
 const history=[],end=Number(a.price.replaceAll(',',''))+(a.id==='BTC'&&perp?94:0);
 let seed=a.id==='BTC'?8191:2707;
 const rand=()=>((seed=(Math.imul(seed,1664525)+1013904223)>>>0)/4294967296)-.5;
 let n=0;
 for(let i=0;i<90;i++){
 const t=i/89;n=n*.56+rand()*.026;const x=1-.14*(1-t)+Math.sin(t*11)*.038*(1-t)+n;
 const c=i===89?end:end*x,o=history.length?history.at(-1).c*(1+.008*Math.sin(i*1.41)*Math.cos(i*.26)):c*(1+rand()*.018);
 history.push({c,o,h:Math.max(c,o)*(1+.009+Math.abs(rand())*.011),l:Math.min(c,o)*(1-.008-Math.abs(rand())*.01)});
 }
 return history;
}
function chart(a){
 if(a.empty)return '<div class="chart-empty">没有模拟行情<br><small>不能为缺资料的标的生成价格区间</small></div>';
 const d=[7,30,90][s.range],out=timeSeries(a,s.metric==='perp').slice(-d),end=out.at(-1).c;
 const y0=Math.min(...out.map(x=>x.l)),y1=Math.max(...out.map(x=>x.h)),xi=i=>16+(i+.5)*(510/d),yi=v=>180-(v-y0)/(y1-y0)*157;
 const day=i=>new Date(Date.UTC(2026,10,6)-(d-1-i)*86400000).toISOString().slice(5,10).replace('-','/');
 const fmt=v=>v.toLocaleString('en-US',{maximumFractionDigits:a.id==='BTC'?0:2,minimumFractionDigits:a.id==='BTC'?0:2});
 return `<svg viewBox="0 0 602 220" class="candles" role="img" aria-label="合成行情，${['近 7 天','近 30 天','近 90 天'][s.range]}，末值 ${fmt(end)} ${a.unit}">${[0,.25,.5,.75,1].map(n=>`<path class="gridline" d="M15 ${180-n*157}h514"/><text x="588" y="${184-n*157}" text-anchor="end">${fmt(y0+n*(y1-y0))}</text>`).join('')}
 ${out.map((k,i)=>`<g data-close="${k.c.toFixed(6)}" class="${k.c>k.o?'bar-up':'bar-down'}"><path d="M${xi(i)} ${yi(k.h)}V${yi(k.l)}"/><rect x="${xi(i)-Math.min(5,163/d)}" y="${Math.min(yi(k.c),yi(k.o))}" width="${Math.min(10,326/d)}" height="${Math.max(1,Math.abs(yi(k.c)-yi(k.o)))}"/></g>`).join('')}
 <path class="close-line" d="M15 ${yi(end)}h514"/><text x="15" y="211">${day(0)}</text><text x="275" y="211" text-anchor="middle">${day(Math.floor(d/2))}</text><text x="528" y="211" text-anchor="end">11/06</text></svg>`;
}
function marketPanel(){
 const a=now();
 return `<aside class="marketpanel"><div class="market-top"><div class="eyebrow">MARKET SNAPSHOT · 合成行情</div><div class="quote"><div><h2>${a.name} <small>${a.code}</small></h2><div class="big-price">${a.id==='BTC'&&s.metric==='perp'?'78,514':a.price} <small>${a.unit}</small></div></div><div class="quote-side"><span class="pill">${a.empty?'未提供':a.id==='BTC'&&s.metric==='perp'?'永续标记价':a.change}</span><small>${a.stamp}</small></div></div></div>
 <div class="chartbar"><div class="toggle" aria-label="价格窗口">${['7 天','30 天','90 天'].map((v,i)=>`<button data-action="range" data-v="${i}" aria-pressed="${s.range===i}">${v}</button>`).join('')}</div>
 ${a.id==='BTC'?`<div class="toggle" aria-label="价格口径">${[['price','现货'],['perp','永续']].map(([v,t])=>`<button data-action="metric" data-v="${v}" aria-pressed="${s.metric===v}">${t}</button>`).join('')}</div>`:'<span class="sub">展示合成 OHLC</span>'}</div>${chart(a)}
 <dl class="metrics">${a.metrics.map(([k,v])=>`<div><dt>${k}</dt><dd>${v}</dd></div>`).join('')}</dl>
 <div class="market-foot">${btn('dialog','核对口径与原文','sources','plain','file')}${btn('dialog','本地复盘','reviews','plain','note')}</div></aside>`;
}
function overview(){
 return `<section class="right-panel"><div class="right-switch">${[['run','运行'],['sources','来源']].map(([k,t])=>`<button data-action="inspector" data-v="${k}" aria-pressed="${s.inspector===k}">${t}</button>`).join('')}</div>
 <div class="overview-content">${s.inspector==='run'?runView()+sources():sources()}</div>
 <div class="panel-footer">${btn('dialog','本地复盘','reviews','plain','note')}</div></section>`;
}
function render(push=false){
 const prev=$('#chat-scroll')?.scrollTop||0,was=document.activeElement?.id==='ask',start=was?$('#ask').selectionStart:0,end=was?$('#ask').selectionEnd:0;
 const id=idOf(),a=now(),j=id&&s.jobs?.thread===id?s.jobs:null;
 s.official=official.draw();
 header();manager.changed();
 const isOfficial=s.official;
 document.body.classList.toggle('bp-official-mode',official.active());
 if(isOfficial)return;
 if(s.page!=='chat'){
  $('#body').innerHTML=pview.page();pview.bind();official.sampleControls();
  if($('#instrument'))$('#instrument').onchange=e=>{setMarket(e.target.value);$('#instrument')?.focus();};
  return;
 }
 const live=j?`<div class="running" role="status"><i></i>${E(j.local?localApi.status(j.local):modes[j.i][1])} <small>${j.local?'本机规则执行':'离线回放 '+(j.i+1)+'/3'}</small></div>`:'';
 const chat=`<section class="chat"><div class="chat-top">${titleRow(a)}</div><div id="chat-scroll" class="chat-flow" aria-label="当前会话">${thread()}${live}</div>${composer()}</section>`;
 const conversation=`<div class="grid-b">${s.tier==='desk'?'':`<div class="utility">${contextBar()}<div>${btn('new','新对话',undefined,'plain','plus')}</div></div>`}${chat}</div>`;
 $('#body').innerHTML=s.tier==='desk'?`<div class="workbench-view ${wb.panelVisible()?'':'objects-folded'}">${wb.panel()}${conversation}</div>`:conversation;
 official.sampleControls();
 if($('#instrument'))$('#instrument').onchange=e=>{setMarket(e.target.value);$('#instrument')?.focus();};
 const flow=$('#chat-scroll');flow.scrollTop=push?flow.scrollHeight:prev;
 const input=$('#ask');if(!input)return;input.oninput=()=>{s.draft=input.value;const b=$('[data-action=send]');if(b)b.disabled=!!s.jobs||!s.draft.trim();wb.onInput(input);};
 input.onkeydown=e=>{if(wb.key(e))return;if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing&&e.keyCode!==229){e.preventDefault();send();}};
 if(was){input.focus({preventScroll:true});input.setSelectionRange(start,end);}
 wb.rebind();
 if(localApi?.available())readVisibleLocal();
}
const dialog=$('#dialog');
function dialogUI(heading,body,size='drawer'){
 dialog.className=size;
 dialog.innerHTML=`<header class="dialog-head"><div><div class="eyebrow">价格之外 · 模拟样本</div><h2 id="dialog-title">${heading}</h2></div><button type="button" data-action="close" class="square" aria-label="关闭">${icon('close',21)}</button></header><div class="drawer-content">${body}</div>`;
 if(!dialog.open){s.focus=document.activeElement;dialog.showModal();}else dialog.scrollTop=0;
 (dialog.querySelector('[autofocus]')||dialog.querySelector('button')).focus({preventScroll:true});
}
function showDialog(type){
 if(type==='context'){dialogUI('运行与来源',runView()+sources());return;}
 if(type==='sources'){dialogUI('来源与口径',sources());return;}

 if(type==='reviews'){
 const rows=store.reviews.filter(x=>x.asset===s.asset);
 dialogUI('本地复盘',`<p class="sub">${now().name} · ${rows.length} 条 · 仅保存在此候选页面。没有提醒和外部同步。</p>${rows.length?rows.map(r=>`<article class="review-row"><span class="pill">${r.done?'已核对':'待核对'}</span><p>${E(r.text)}</p><small>${E(r.stamp)}</small><div class="answer-actions">${btn('reviewtoggle',r.done?'改回待核对':'标记已核对',r.id,'outline','check')}${store.threads.some(t=>t.id===r.thread&&t.asset===r.asset)?btn('reviewthread','回原会话',r.thread,'plain','msg'):'<span class="pill">原会话已删除或不可用</span>'}</div></article>`).join(''):'<p class="sub hint">当前对象还没有复盘，试试回答下方的「存复盘」。</p>'}`);
 }
}
function cite(i){
 const a=now(),r=a.refs[i];if(!r)return;
 dialogUI('证据 '+(i+1),`<div class="pane-heading"><div><span class="eyebrow">${a.name} · ${a.code}</span><h2>${r.name}</h2></div><span class="pill">合成原文</span></div>
 <p class="sub">${r.loc}</p><blockquote>${r.text}</blockquote><p class="sub">${r.when}</p><div class="review-row"><h3>注意口径</h3><p>${i===1?a.counter:a.id==='BTC'?'同一市场与同一时点才可直比；现货中间价与永续标记价不是成交或报价。':'指标来自同一报告期，但经营现金流是合并口径，净利润是归母口径。两者相除只能作粗略比较。'}</p></div>
 <div class="answer-actions">${btn('cite','看另一条原文',i===0?1:0,'outline','file')}${btn('evidencefollow','用这份资料追问',i,'primary','msg')}</div>`);
}
function review(mid){
 const t=active(),a=now();if(!t||a.empty)return;
 dialogUI('保存本地复盘',`<p class="sub">${a.name} · ${a.stamp}</p><label>下次核对什么<textarea id="review-input" rows="4" maxlength="500" autofocus>${E(a.next)}</textarea></label><p class="sub">仅记录复盘条件，试验候选不会联网、定期提醒或验证投资结果。</p><div class="answer-actions">${btn('close','取消',undefined,'outline')}${btn('review-save','保存',mid,'primary','check')}</div>`,'compact');
}
function ensure(){
 const a=now();if(active())return active();
 const newT={id:uid(),asset:a.id,title:'',createdAt:Date.now(),updatedAt:Date.now(),log:[]};
 wb.forgetDraft(a.id,null);
 s.active[a.id]=newT.id;store.threads.unshift(newT);return newT;
}
function kind(text,a,t){
 if(a.empty)return 'empty';
 if(/下单|仓位|买入|买不买|卖出|能买|能卖|该买|该卖|价格预测|几倍收益|目标价|交易策略|写程序|账户|个股推荐|开户|以太坊|eth\b|港股/i.test(text))return 'unknown';
 if(/什么是|什么意思|是什么意思|怎么理解/.test(text)&&((a.id==='BTC'&&/资金费率/.test(text))||(a.id==='BP01'&&/经营现金流/.test(text))))return 'concept';
 if(/反例|反证|别的解释|风险|验收|账龄|坏账|推翻|证伪|别的可能/.test(text))return 'counter';
 if(/接下来应该核对/.test(text))return 'follow';
 if(/资料|来源|证据|出处|原文|哪里|根据/.test(text))return 'source';
 if(/下次|复盘|怎么核对|如何核对|继续|追问|下一步|接下来|接着/.test(text))return t.log.filter(x=>x.by==='agent').length?'follow':'fact';
 if(a.id==='BTC'&&/币|BTC|现货|合约|标记|永续|成交|溢价|资金费率/i.test(text))return 'fact';
 if(a.id!=='BTC'&&/利润|财报|财务|现金|回款|收入|应收|砚川/.test(text))return 'fact';
 return 'unknown';
}
function readVisibleLocal(){
 const current=active();
 for(const m of (current?.log||[]).slice(-40)){
  if(m.topic!=='local'||m.assetId!==current.asset||localViews.has(m.id))continue;
  localViews.set(m.id,null);
  localApi.reportFor(m).then(r=>localViews.set(m.id,r),e=>localViews.set(m.id,{error:e.message})).finally(()=>{
   if(active()===current&&!s.jobs)render();
  });
 }
}
function resumeLocal(t,m){
 if(s.jobs||!localApi?.supports(asset(t.asset))||m.assetId!==t.asset)return;
 if(!persistNow()){toast('浏览器无法保存原任务编号，未提交本机研究。');return;}
 m.manual=false;
 const j={thread:t.id,asset:t.asset,i:0,id:m.id,local:m};
 s.jobs=j;render(true);
 let last=m.state;
 localApi.observe(m,()=>{
  persistNow();
  if(m.state!==last&&active()===t){last=m.state;render(true);}
 }).then(()=>{
  m.topic='local';m.manual=false;
 },e=>{
  m.manual=true;
  toast(e.message+' 可从原记录接回。');
 }).finally(()=>{
  if(s.jobs===j)s.jobs=null;
  t.updatedAt=Date.now();persistNow();render(active()===t);
 });
}
function send(){
 if(s.jobs||active()?.archived)return;
 const text=s.draft.trim();if(!text)return;
 const refs=wb.stage(),t=ensure(),a=now(),base=kind(text,a,t);
 if(localMode===a.id&&localApi?.supports(a)){
  if(!t.title)t.title=text.slice(0,26);
  const m=refs.length?{by:'agent',topic:'local-refused',id:uid()}:localApi.newIntent(text,uid(),a);
  t.log.push({by:'user',text,refs},m);t.updatedAt=Date.now();s.draft='';
  if(m.topic==='local-pending')resumeLocal(t,m);else{persistNow();render(true);}
  return;
 }
 const topic=/下单|开仓|平仓|买入|卖出|帮我交易|账号密码|验证码/.test(text)?'unknown':wb.replyKind(refs,a,text)||base;
 if(!t.title)t.title=text.slice(0,26);
 t.log.push({by:'user',text,refs});t.updatedAt=Date.now();s.draft='';persistNow();
 const j={thread:t.id,asset:a.id,i:0,topic,id:uid(),refs};s.jobs=j;render(true);
 function advance(){
 if(s.jobs!==j)return;
 if(j.i<2){j.i++;render(true);j.timer=setTimeout(advance,420);return;}
 // Capture the original thread. No late message can land on a different object.
 t.log.push({by:'agent',topic:j.topic,id:j.id,refs:j.refs});t.updatedAt=Date.now();s.jobs=null;persistNow();render(true);
 }
 j.timer=setTimeout(advance,430);
}
function stop(){
 const j=s.jobs;if(!j)return;
 if(j.local){j.local.cancelWanted=true;persistNow();toast('正在请求停止，结果以本机回执为准。');return;}
 clearTimeout(j.timer);s.jobs=null;
 const t=store.threads.find(x=>x.id===j.thread&&x.asset===j.asset);
 t?.log.push({by:'agent',topic:'stop',id:j.id});persistNow();
 const open=dialog.open;render(true);if(open)showDialog('context');
 toast('已停止。没有生成研究结论。');focusInput();
}
function task(k,v){
 if(k==='railasset'||k==='asset'||k==='sprofile'||k==='market')official.reset();
 if(official.active()&&['previewdata','previewreport','cite','reviewthread'].includes(k)){
  toast('官方数据与演示报告分开；如要看样例请切回样例数据。');return;
 }
 if(k==='sessionrestorehere'){
  const t=active();if(t?.archived&&t.id===v){t.archived=false;persistNow();render();focusInput();toast('会话已恢复');}return;
 }
 if(manager.handler(k,v))return;
 if(active()?.archived&&['send','draft','evidencefollow','concept','wbadd','wbpicker','wbpick','wbremove'].includes(k)){toast('已归档会话只读，恢复后可续问。');return;}
 if(wb.handler(k,v)||pview.handler(k,v))return;
 const st=active(),a=now();
 if(k==='local-mode'){localMode=localMode===a.id?null:a.id;render();focusInput();return;}
 if(k==='local-retry'){const m=st?.log.find(x=>x.id===v&&x.topic==='local-pending');if(m)resumeLocal(st,m);return;}
 if(k==='local-report-retry'){localViews.delete(v);readVisibleLocal();return;}
 if(k==='local-evidence'){const data=localViews.get(v);if(st?.log.some(x=>x.id===v&&x.topic==='local')&&data?.report)dialogUI('已冻结的本机证据',localApi.evidenceMarkup(data));return;}
 if(k==='new'){wb.changeThread(null);s.page='chat';s.railMobile=false;s.active[a.id]=null;if(dialog.open)dialog.close();render();focusInput();}
 if(k==='sprofile'){s.page='profile';s.railMobile=false;setMarket(v);$('#body').focus({preventScroll:true});}
 if(k==='railasset'||k==='asset'){if(dialog.open)dialog.close();s.railMobile=false;setMarket(v);if(k==='railasset'){const el=$('[data-action=railasset][data-v="'+v+'"]');if(el&&el.getClientRects().length)el.focus({preventScroll:true});else $('#body').focus({preventScroll:true});}}
 if(k==='market'){const target=+v?'BTC':(a.market==='A 股'?a.id:'BP01');setMarket(target);$('[data-action=market][data-v="'+v+'"]')?.focus({preventScroll:true});}
 if(k==='session'||k==='reviewthread'){
 const t=store.threads.find(x=>x.id===v&&x.asset===a.id);if(!t){toast('原会话已删除或不可用，复盘记录仍在。');return;}
 wb.changeThread(t.id);s.active[a.id]=t.id;s.page='chat';if(dialog.open)dialog.close();render(true);focusInput();
 }
 if(k==='dialog')showDialog(v);
 if(k==='close')dialog.close();
 if(k==='inspector'){s.inspector=v;render();$('[data-action=inspector][data-v="'+v+'"]')?.focus();}
 if(k==='range'){s.range=+v;render();$('[data-action=range][data-v="'+v+'"]')?.focus();}
 if(k==='metric'){s.metric=v;render();$('[data-action=metric][data-v="'+v+'"]')?.focus();}
 if(k==='cite')cite(+v);
 if(k==='draft'||k==='evidencefollow'){
 if(dialog.open){s.focus=null;dialog.close();}
 appendDraft(k==='draft'?q(a,+v):(+v===0?'依据第一条原文，哪部分可以确认？':'第二条证据有没有别的解释？'));
 }
 if(k==='concept'){const text=a.id==='BTC'?'资金费率是什么意思？':'什么是经营现金流？';if(s.draft.trim()||s.jobs)appendDraft(text);else {s.draft=text;send();}}
 if(k==='send')send();
 if(k==='stop')stop();
 if(k==='review')review(v);
 if(k==='review-save'){
 const text=$('#review-input')?.value.trim();if(!text||!st)return;
 store.reviews.unshift({id:uid(),asset:a.id,thread:st.id,answer:v,text,stamp:a.stamp,done:false});persistNow();dialog.close();toast(persist?'已保存到本地复盘':'已临时保存，本浏览器不支持持久化');
 }
 if(k==='reviewtoggle'){
 const r=store.reviews.find(x=>x.id===v&&x.asset===a.id);if(!r)return;r.done=!r.done;persistNow();if(dialog.open)showDialog('reviews');else {render();$('[data-action=reviewtoggle][data-v="'+v+'"]')?.focus();}
 }
}
const pview=window.MakeResearchPreview({$,E,now,assets,icon,btn,chart,timeSeries,contextBar,s,store,persistNow,render,toast,workbenchPage:()=>wb.portfolio(),closeModal:()=>{if(dialog.open){s.focus=null;dialog.close();}},prefill:appendDraft});
const official=window.MakeInlineMarket({body:$('#body'),page:()=>s.page,asset:()=>s.asset,rerender:()=>render(),closePreview:()=>pview.closePreview()});
const wb=window.MakeWorkBench({$,E,now,assets,icon,btn,s,store,active,render,toast,dialogUI,stop,getReplay:()=>pview.getReplay(),enter:(id,thread,answer)=>{
 if(thread&&!store.threads.some(x=>x.id===thread&&x.asset===id)){toast('原会话已删除或不可用，复盘记录仍在。');return;}
 const page=s.page;s.page='chat';if(!setMarket(id)){s.page=page;return;}
 if(thread){wb.changeThread(thread);s.active[s.asset]=thread;render(true);const target=answer&&document.querySelector('[data-answer="'+CSS.escape(answer)+'"]');target?.scrollIntoView({block:'nearest'});}
 $('#body').focus({preventScroll:true});
 }});
const manager=window.MakeSessionManager({$,E,icon,btn,now,idOf,store,s,dialogUI,dialog,persist:persistNow,hasDraft:wb.hasDraft,render,toast,closePreview:pview.closePreview,
 openThread:t=>{
  if(t.asset!==s.asset)return;
  wb.changeThread(t.id);s.active[s.asset]=t.id;s.page='chat';
  dialog.close();render(true);
 },
 deleteThread:t=>{
  if(s.jobs?.thread===t.id||wb.hasDraft(t.asset,t.id))return false;
  if(s.active[t.asset]===t.id){wb.changeThread(null);s.active[t.asset]=null;}
  wb.forgetDraft(t.asset,t.id);
  store.threads=store.threads.filter(x=>x.id!==t.id);
  if(!store.deletedThreads.includes(t.id))store.deletedThreads.push(t.id);
  const saved=persistNow();render();return saved;
 }
});
document.addEventListener('click',e=>{const b=e.target.closest('[data-action]');if(b)task(b.dataset.action,b.dataset.v);});
dialog.addEventListener('close',()=>{if(dialog.open)return;if(!manager.close())s.focus?.isConnected&&s.focus.focus({preventScroll:true});});
render();
if(localApi?.available()){
 const pair=store.threads.filter(t=>localApi.supports(asset(t.asset))&&!t.archived).flatMap(t=>t.log.filter(m=>m.topic==='local-pending').map(m=>[t,m])).at(-1);
 if(pair&&!pair[1].manual)resumeLocal(...pair);
}
})();


'use strict';
window.MakeResearchPreview=function(x){
 const { $,E,now,assets,icon,btn,chart,timeSeries,contextBar,s,store,persistNow,render,toast,closeModal,prefill,workbenchPage }=x;
 const catalog={
 BP01:{
  scope:'2026 年前三季度 · 人民币合并报表 / 归母利润分别列示', snap:'财报披露时间：2026-10-28 18:00 北京时间',
  fields:[['归母净利润','8.40 亿元','三季报合并主要会计数据表中的归母净利润。不是公司全部净利润。',0],['经营现金流','5.38 亿元','合并现金流量表「经营活动产生的现金流量净额」。',0],['现金流 / 归母净利润','约 64%','5.38 ÷ 8.40 ≈ 64.0%。两者口径不同，仅用于粗略比较，不是回款率或净利润现金比率。',0],['应收账款变动','+31%','同一报表期末应收账款同比，附注中未提供期后回款明细。',1]],
  title:'利润在涨，回款还需要确认',
  brief:'这不是一份预测。先分清利润涨了和钱已经到账是两件事，再用期后回款验证原因。'
 },
 BTC:{
  scope:'模拟市场 A · BTC/USD · 同一截止时间 · 点时价 / 24h 成交量 / 8h 资金费率',snap:'采样截止：2026-11-06 07:00 UTC / 15:00 北京时间',
  fields:[['现货中间价','$78,420','同一市场买卖报价的中间值，不能视为可成交价。',0],['永续标记价','$78,514','同一市场永续合约标记价，用途与现货中间价不同。',0],['永续相对现货溢价','约 0.12%','(78,514 − 78,420) ÷ 78,420 ≈ 0.12%。单场所同期的口径对照，不是可成交价差。',0],['24h 现货量变化','−8.4%','该市场滚动 24 小时现货成交量对比此前 24 小时。',1],['资金费率 / 8 小时','+0.010%','永续多空定期支付的费用，正值表示多头向空头支付。',1]],
  title:'永续溢价不能证明现货需求增强',
  brief:'先把合约价格、现货价格和现货成交量放在同一时点对照。不要从一条溢价直接推断买盘。'
 }};
 const dateAt=i=>new Date(Date.UTC(2026,10,6)-(89-i)*86400000).toISOString().slice(0,10);
 const eys=text=>`<div class="eyebrow">${text}</div>`;
 const controls=(label,id,items,current)=>`<div class="toggle" aria-label="${label}">${items.map(([k,l])=>`<button data-action="${id}" data-v="${k}" aria-pressed="${String(k)===String(current)}">${l}</button>`).join('')}</div>`;
 const connections=window.BeyondPreviewConnections;
 const hookContext={$,E,icon,btn,now,s,render,toast,controls,proTitle,proContext,assets,store,persistNow};
 const sidebar=window.MakeSidebar(hookContext);
 const appViews=[['chat','研究员'],['market','行情'],['backtest','回测'],['strategy','策略'],...(connections?[['connections','账户连接']]:[])];
 let dock=null,anchor=null;
 const defaultRule=Object.freeze({window:5,days:60,fee:10});
 const numeric=(k,choices,b)=>choices.includes(Number(store.rule?.[k]))?Number(store.rule[k]):b;
 const rule={
 window:numeric('window',[5,10,20],defaultRule.window),
 days:numeric('days',[30,60,90],defaultRule.days),
 fee:numeric('fee',[0,10,25],defaultRule.fee)
 };
 let result=null, comparing=null, selected=null;
 const pro=globalThis.BeyondProTools;
 const ledger=pro.ledger(store,persistNow);
 const note={invalid:'没有可用的合成数据或参数。',storage:'无法保存到本浏览器；未修改已保存记录。',limit:'本地示例记录已满，没有覆盖旧记录。',missing:'找不到当前标的的记录。',changed:'原计算结果核验不一致，拒绝模拟。',terminal:'该意图已结束，不能再改。',version:'先保存策略版本，再回测并保存本次结果。'};
 const labelFor=p=>pro.labelFor(p);
 const utc=t=>E(t.slice(0,19).replace('T',' '))+' UTC';
 const end=z=>z.rows.at(-1).r;
 function fail(x){toast(note[x.code]||'没有修改记录。');}
 const fmtN=n=>Number(n).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
 function header(){sidebar.header();}
 const dataButton=(n)=>btn('previewdata','查看数字口径',n,'plain','layers');
 function previewPanel(){
 const el=$('#preview'),area=$('#workarea'),a=now(),c=catalog[a.id];
 el.hidden=!dock;area.classList.toggle('with-preview',!!dock);
 if(!dock){el.innerHTML='';return;}
 const isData=dock.kind==='data',i=dock.slot,same=dock.asset===a.id;
 const refIndex=!isData&&i>=0?i:null,ref=refIndex===null?null:a.refs[refIndex];
 const datum=isData&&c&&i>=0?c.fields[i]:null;
 const heading=isData?(datum?datum[0]:'浏览资料数据'):(ref?ref.name:'样例研究简报');
 const badge=isData?'数据口径':ref?'原文片段':'研报简读';
 const title=`<header class="dock-title"><div>${eys(badge)}<h2 id="preview-heading" tabindex="-1">${heading}</h2></div><button data-action="previewclose" class="square" aria-label="关闭资料预览">${icon('close',20)}</button></header>`;
 const switcher=`<div class="dock-nav">${controls('资料类型','previewkind',[['data','数据'],['report','研报']],dock.kind)}<span class="pill">模拟来源</span></div>`;
 let body;
 if(!c||!same)body=`<div class="not-ready"><h3>这个标的没有资料</h3><p>不以其他标的数据代替，也不生成研报。</p></div>`;
 else if(isData){
 const table=`<table class="data-grid"><thead><tr><th>指标</th><th>样本值</th></tr></thead><tbody>${c.fields.map(([t,v],j)=>`<tr ${i===j?'class="selected"':''}><th scope="row">${t}</th><td><button data-action="previewdata" data-v="${j}" class="linked-number">${v}</button></td></tr>`).join('')}</tbody></table>`;
 const note=datum?`<section class="preview-notebox">${eys('取数口径')}<p>${datum[2]}</p><div class="preview-actions">${btn('cite','核对取数原文',datum[3],'plain','file')}${btn('previewask','拿这项继续问',i,'primary','msg')}</div></section>`:'';
 body=`<p class="scope"><b>${a.name} · ${a.code}</b><br>${c.scope}<br>${c.snap}</p>${table}${note}`;
 }else{
 const tabs=`<div class="doc-tabs">${controls('研报与引用','previewreport',[[-1,'简读'],[0,'原文 1'],[1,'原文 2']],i)}</div>`;
 const links=`<div class="preview-actions">${btn('previewask','用这份资料继续问',-1,'primary','msg')}</div>`;
 body=`<p class="scope"><b>${a.name} · ${a.code}</b><br>${c.scope} · 样本版本 v1</p>${tabs}
 ${ref?`<h3>${ref.loc}</h3><p class="scope">${ref.when}</p><blockquote>${ref.text}</blockquote><p class="scope">可核的是样本中的描述，不代表实时事实或投资判断。</p>`:
 `<h3>${c.title}</h3><p>${c.brief}</p><dl class="report-sections"><dt>证据</dt><dd>${a.fact} ${btn('cite','原文 1',0,'plain','file')}</dd><dt>局限</dt><dd>${a.counter} ${btn('cite','原文 2',1,'plain','file')}</dd><dt>下次核对</dt><dd>${a.next}</dd></dl>`}
 ${links}`;
 }
 el.innerHTML=title+switcher+`<div class="dock-content">${body}</div>`;
 }
 function preview(kind,id){
 document.body.classList.toggle('rail-mobile-open',!!s.railMobile);
 const focus=document.activeElement;
 if(!dock){anchor=focus?.closest?.('dialog')?document.querySelector('[data-action=previewreport]'):focus;}
 closeModal();
 dock={kind,slot:Number(id),asset:now().id};
 previewPanel();$('#preview-heading').focus({preventScroll:true});
 }
 function dismiss(restore=true){if(!dock)return false;dock=null;previewPanel();if(restore){const f=anchor?.isConnected&&anchor.getClientRects().length?anchor:document.querySelector('#brandbar .rail-toggle');f?.focus({preventScroll:true});}anchor=null;return true;}
 function metrics(a){
 const c=catalog[a.id];if(!c)return '';
 return `<div class="quote-data">${c.fields.slice(0,4).map(([label,value],j)=>`<div><small>${label}</small><button data-action="previewdata" data-v="${j}" class="linked-number">${value}</button></div>`).join('')}</div>`;
 }
 function proTitle(en,cn,copy){
 return `<div class="pro-title">${eys(en)}<h1>${cn}</h1><p>${copy}</p></div>`;
 }
 function proContext(){return `<div class="pro-context">${contextBar()}<span class="pill">离线试用 · 不交易</span></div>`;}
 function proEmpty(){
 return '<div class="not-ready"><h3>没有合成行情</h3><p>切换到砚川精工或比特币后体验。不会用其他标的或历史数字填补。</p></div>';
 }
 function marketPage(){
 const a=now();
 const win=controls('时间窗口','range',[[0,'7 天'],[1,'30 天'],[2,'90 天']],s.range);
 const types=a.id==='BTC'?controls('价格口径','metric',[['price','现货'],['perp','永续']],s.metric):'';
 return proTitle('Market · 合成行情','行情', '先看标的、时间与价格口径，再跳回同一会话继续研究。')+proContext()+`<section class="pro-card marketcard">
 <header class="pro-row"><div><h2>${a.name} <small>${a.code}</small></h2><p class="sub">${a.stamp}</p></div>
 <div class="quote-latest"><div class="big-price">${a.id==='BTC'&&s.metric==='perp'?'78,514':a.price} <small>${a.unit}</small></div>${!a.empty&&!(a.id==='BTC'&&s.metric==='perp')?`<span class="quote-change ${a.change.startsWith('+')?'rising':'falling'}">${a.change}</span>`:''}</div></header>
 <div class="pro-row">${win}${types}</div>${a.empty?proEmpty():chart(a)}${metrics(a)}
 <div class="preview-actions">${btn('propage','回研究员','chat','primary','msg')}${btn('previewdata','核对数据来源',-1,'outline','file')}</div></section>`;
 }
 function equity(a,p){
  const bars=timeSeries(a,false).slice(-p.days), dates=bars.map((_,i)=>dateAt(90-bars.length+i));
  return pro.replay(a.id,p,bars,dates,()=>new Date().toISOString());
 }
 function lines(z){
 const H=181,W=620,left=4,side=43,rows=z.rows,vals=rows.flatMap(r=>[r.b,r.r]),low=Math.min(98,...vals),hi=Math.max(102,...vals);
 const xy=(v,i)=>[left+(W-side-left)*i/(rows.length-1),H-19-((v-low)/(hi-low))*(H-34)];
 return `<svg class="equity-chart" viewBox="0 0 ${W} ${H}" aria-label="规则与持有基准的样本净值曲线" role="img">
 ${[0,.25,.5,.75,1].map(i=>{const v=low+(hi-low)*i,y=xy(v,0)[1];return `<path class="g" d="M${left} ${y}H${W-side}"/><text x="${W-1}" y="${y+4}" text-anchor="end">${fmtN(v)}</text>`}).join('')}
 ${[['r','line-rule'],['b','line-base']].map(([k,cls])=>`<polyline class="${cls}" points="${rows.map((r,i)=>xy(r[k],i).map(o=>o.toFixed(1)).join(',')).join(' ')}"/>`).join('')}
 <text x="4" y="${H-1}">${z.from}</text><text x="${W-side}" y="${H-1}" text-anchor="end">${z.to}</text>
 </svg>`;
 }
 function versions(a){
  const versions=ledger.versions(a.id);
  return `<section class="pro-card"><h2>策略版本</h2><p class="sub">修改仅影响工作草稿。保存会冻结版本；旧版不会被覆盖。</p>
  ${versions.length?versions.map(v=>`<div class="pro-row"><div><b>${E(labelFor(v.p))}</b><p class="sub">${utc(v.at)} · ${E(v.id.slice(-8))}</p></div>${btn('loadrule','载入到草稿',v.id,'outline','clock')}</div>`).join(''):'<div class="not-ready">还没有保存版本。</div>'}</section>`;
 }
 function comparable(a,b){return !!(a&&b&&a.asset===b.asset&&a.release===b.release&&a.from===b.from&&a.to===b.to&&JSON.stringify(a.bars)===JSON.stringify(b.bars));}
 function savedRuns(a,z,matching){
  const rows=ledger.replays(a.id), chosen=rows.find(x=>x.id===comparing);
  const label=z&&chosen?comparable(z,chosen.result)?`<p class="sub">同区间、同一批合成价格。当前规则净值 ${fmtN(end(z))}，所选对照 ${fmtN(end(chosen.result))}；差值 ${fmtN(end(z)-end(chosen.result))}。</p>`:'<p class="sub">参数结果不共享同一个样本窗口或价格版本，不作直接比较。</p>':'';
  return `<section class="pro-card"><div class="pro-row"><h2>已保存回放</h2>${z&&matching?btn('savereplay','保存本次回放',undefined,'outline','check'):''}</div>
   <p class="sub">保存使用的合成开盘、收盘和参数；载入时用原数据重算，不读更新后的样本。</p>${label}
   ${rows.length?rows.map(item=>`<div class="pro-row"><div><b>${E(labelFor(item.result.p))}</b><p class="sub">${E(item.result.from)} 至 ${E(item.result.to)} · ${item.version?'已绑定策略版本':'未绑定策略版本'}</p></div><div class="preview-actions">${btn('reopenreplay','打开并重算核对',item.id,'outline','clock')}${z&&matching&&item.id!==selected?btn('comparereplay',item.id===comparing?'移除对照':'选为对照',item.id,'outline','layers'):''}</div></div>`).join(''):'<div class="not-ready">还没有保存的合成回放。</div>'}</section>`;
 }
 function paperRuns(a,z,matching){
  const saved=ledger.replays(a.id).find(x=>x.id===selected);
  const intents=ledger.intents(a.id);
  const enabled=!!(z&&matching&&saved?.version);
  return `<section class="pro-card"><div class="pro-row"><h2>纸面模拟 · 不连接账户</h2>${enabled?btn('paperplan','冻结本次模拟意图',saved.id,'outline','layers'):''}</div>
  <p class="sub">只用回放最后一个合成日的开盘口径和策略状态。先冻结再确认；确认只落本机记录，不向任何平台发送请求。</p>
  ${!enabled?'<p class="sub">先保存策略版本，再运行、保存或打开与该版本绑定的回放。</p>':''}
  ${intents.length?intents.map(item=>`<div class="pro-row"><div><b>${item.phase==='confirmed'?'已记录纸面结果':item.phase==='cancelled'?'模拟意图已撤销':'待确认模拟意图'}</b><p class="sub">${E(item.day)} · ${item.virtualPrevious} → ${item.virtualTarget} 单位模拟持仓 · 合成开盘 ${fmtN(item.virtualOpen)} ${E(a.unit)} · 编号 ${E(item.id.slice(-8))}${item.confirmedAt?' · '+utc(item.confirmedAt):''}</p></div>
   ${item.phase==='frozen'?'<div class="preview-actions">'+btn('papercancel','撤销意图',item.id,'outline','close')+btn('paperconfirm','确认仅写入纸面记录',item.id,'primary','check')+'</div>':'<span class="pill">仅本机模拟</span>'}</div>`).join(''):'<div class="not-ready">未创建纸面模拟意图。没有真实订单。</div>'}</section>`;
 }
 function backtest(){
 const a=now(),z=result?.asset===a.id?result:null,match=z&&Object.keys(rule).every(k=>rule[k]===z.p[k]),last=z?.rows.at(-1);
 return proTitle('Rule replay · 合成样本', '回测', '计算一段合成样本上的规则行为，理解成本、对照基准和小样本局限。')+proContext()+`<section class="pro-card">
 <div class="pro-row"><div><h2>规则与持有基准</h2><p class="sub">窗口 ${rule.window} 日。T 日收盘生成信号，T+1（下一个合成样本日）开盘调整模拟仓位。</p></div>${btn('propage','编辑策略','strategy','outline','layers')}</div>
 <div class="factors"><div><b>窗口样本</b>${controls('合成样本天数','ruleDays',[[30,'30 日'],[60,'60 日'],[90,'90 日']],rule.days)}</div>
 <div><b>每次切换成本</b>${controls('单次切换成本','ruleFee',[[0,'0 bp'],[10,'10 bp'],[25,'25 bp']],rule.fee)}</div>
 ${a.empty?'':btn('runtest','运行样本回放',undefined,'primary','arrow')}</div>
 <p class="sub">计划样本：${a.empty?'无样本':dateAt(90-rule.days)+' 至 '+dateAt(89)+' · 自然日合成 OHLC，非交易日历'}。1 bp = 0.01%，不含滑点与税费。${a.id==='BTC'?' BTC 使用模拟市场 A 的现货序列，不计永续资金费率。 ':''}</p>
 ${a.empty?proEmpty():z?`<div class="replay-result" aria-live="polite">
 <div class="pro-row"><h3>样本对照结果 · 初始净值 100</h3><span class="pill ${match?'':'warn'}">${match?'已计算':'参数有改动，请重新运行'}</span></div>
 <p class="sub">${z.from} 至 ${z.to} · ${z.p.days} 个合成日 · 均线 ${z.p.window} 日 · 单次 ${z.p.fee} bp</p>
 <div class="legend"><span>规则</span><span>持有基准</span></div>${lines(z)}
 <table class="data-grid replay-grid"><thead><tr><th scope="col">比较项</th><th scope="col">规则</th><th scope="col">持有基准</th></tr></thead><tbody>
 <tr><th scope="row">期末模拟净值</th><td>${fmtN(last.r)}</td><td>${fmtN(last.b)}</td></tr>
 <tr><th scope="row">最大回撤（收盘）</th><td>${(z.drawdown.r*100).toFixed(2)}%</td><td>${(z.drawdown.b*100).toFixed(2)}%</td></tr>
 <tr><th scope="row">切换次数</th><td>${z.swaps}</td><td>1</td></tr></tbody></table>
 <p class="sub">基准自首个可执行开盘持有至最后一日收盘。最后按收盘价计值、不强制卖出；结果不代表真实收益或未来表现。</p></div>`:
 '<div class="not-ready"><h3>等待运行</h3><p>这里不预填成绩。按上方按钮后，才会用当前参数计算样本。</p></div>'}
 </section>`+(a.empty?'':savedRuns(a,z,match)+paperRuns(a,z,match));
 }
 function strategy(){
 const a=now();
 if(a.empty)return proTitle('Rule setup · 研究规则','策略','没有可绑定的样本，保留旧版本，不创建新版本。')+proContext()+proEmpty();
 return proTitle('Rule setup · 研究规则', '策略', '这里只编辑研究用的样本规则，不生成委托、推荐或开仓建议。')+proContext()+`<section class="pro-card">
 <div class="pro-row"><div><h2>价格与移动平均线</h2><p class="sub">用同一个简单规则调不同平均窗口。</p></div><span class="pill">演示规则</span></div>
 <div class="factors"><div><b>均线窗口</b>${controls('均线窗口','ruleWindow',[[5,'5 日'],[10,'10 日'],[20,'20 日']],rule.window)}</div></div>
 <div class="rule-steps"><div><span>01 · 观察</span><p>只用已知收盘价计算最近 ${rule.window} 日滚动平均。</p></div><div><span>02 · 判定</span><p>T 日收盘高于均线，下一期开盘使用模拟持有状态；否则使用模拟空仓状态。</p></div><div><span>03 · 对照</span><p>同一段合成行情比较持有基准，并记下交易成本、最大回撤与本次局限。</p></div></div>
 <div class="preview-actions">${btn('propage','带当前规则去回测','backtest','primary','arrow')}${btn('saverule','保存策略版本',undefined,'outline','check')}</div></section>`+versions(a);
 }
 function page(){
 if(s.page==='portfolio'&&s.tier==='desk')return workbenchPage();
 if(sidebar.isShared(s.page))return `<div class="pro-wrap">${sidebar.page()}</div>`;
 if(s.page==='connections'&&connections)return `<div class="pro-wrap">${connections.page(hookContext)}</div>`;
 return `<div class="pro-wrap">${s.page==='market'?marketPage():s.page==='backtest'?backtest():strategy()}</div>`;
 }
 function sync(){
 document.body.className='mode-b '+(s.tier==='desk'?'profile-desk':'profile-learn');
 header();
 if(dock&&dock.asset!==now().id)dismiss(false);else if(dock && $('#preview').hidden)previewPanel();
 }
 function handler(k,v){
 if(sidebar.clicked(k,v))return true;
 if(s.tier==='desk'&&connections?.handle?.(k,v,hookContext))return true;
 if(k==='tier'){
 s.tier=v==='desk'?'desk':'learn';store.tier=s.tier;persistNow();if(!sidebar.allowed(s.page))s.page='chat';
 render();$('[data-action=tier][data-v='+s.tier+']')?.focus({preventScroll:true});return true;
 }
 if(k==='propage'){
 if(!sidebar.allowed(v))return true;
 s.page=v;sidebar.clearMobile();
 render();const rail=$('#rail [data-action=propage][data-v='+s.page+']');if(rail?.getClientRects().length)rail.focus({preventScroll:true});else $('#body').focus({preventScroll:true});return true;
 }
 if(k==='cite'||k==='previewdata'||k==='previewreport'||k==='previewkind'){
 sidebar.clearMobile();preview(k==='previewkind'?v:k==='previewdata'?'data':'report',k==='previewkind'?-1:v);return true;
 }
 if(k==='previewclose'){dismiss();return true;}
 if(k==='previewask'){
 const a=now(),c=catalog[a.id];if(c){
 const f=Number(v)>=0?c.fields[Number(v)]?.[0]:'这份研报';
 dismiss(false);s.page='chat';prefill('关于'+f+'，接下来应该核对什么？');}
 return true;
 }
 if(k==='dialog'&&v==='sources'){preview('report',-1);return true;}
 if(k==='ruleDays'||k==='ruleFee'||k==='ruleWindow'){
 const keys={ruleDays:'days',ruleFee:'fee',ruleWindow:'window'};
 const allowed={ruleDays:[30,60,90],ruleFee:[0,10,25],ruleWindow:[5,10,20]};
 if(s.tier==='desk'&&allowed[k].includes(+v)){
 rule[keys[k]]=+v;render();$('[data-action="'+k+'"][data-v="'+v+'"]')?.focus({preventScroll:true});}
 return true;
 }
 if(k==='runtest'){
  if(s.tier==='desk'&&!now().empty){
   result=equity(now(),rule);selected=comparing=null;render();$('[data-action=runtest]')?.focus();
   toast(result?'已计算合成样本':'合成样本不足，未计算结果。');
  }
  return true;
 }
 if(['saverule','loadrule','savereplay','reopenreplay','comparereplay','paperplan','paperconfirm','papercancel'].includes(k)){
  if(s.tier!=='desk'||now().empty)return true;
  const asset=now().id;
  if(k==='loadrule'){
   const saved=ledger.versions(asset).find(item=>item.id===v);
   if(!saved){fail({code:'missing'});return true;}
   Object.assign(rule,saved.p);selected=comparing=null;render();$('[data-action=saverule]')?.focus();
   toast('策略版本已载入草稿，原版本没有改变。');return true;
  }
  if(k==='comparereplay'){
   if(!ledger.replays(asset).some(item=>item.id===v))return true;
   comparing=comparing===v?null:v;render();$('[data-action=comparereplay][data-v="'+v+'"]')?.focus();return true;
  }
  let ret;
  if(k==='saverule'){
   ret=ledger.freezeRule(asset,rule);
   if(ret.entry){store.rule={...rule};persistNow();toast(ret.reused?'当前参数已有版本。':'已保存独立策略版本。');}
  }else if(k==='savereplay'){
   if(!result||result.asset!==asset||!pro.eq(result.p,rule))return true;
   ret=ledger.saveReplay(result);
   if(ret.entry){selected=ret.entry.id;toast(ret.reused?'已打开同一份保存记录。':'已保存本次合成回放。');}
  }else if(k==='reopenreplay'){
   ret=ledger.verifyReplay(asset,v);
   if(ret.entry){result=ret.entry.result;Object.assign(rule,result.p);selected=ret.entry.id;comparing=null;toast('已按原样本重新计算，结果一致。');}
  }else if(k==='paperplan'){
   if(selected!==v||!result||result.asset!==asset||!pro.eq(rule,result.p))return true;
   ret=ledger.plan(asset,v);
   if(ret.entry)toast(ret.reused?'该回放已有模拟意图。':'仅冻结本机意图，尚未确认。');
  }else if(k==='papercancel'){
   ret=ledger.cancel(asset,v);
   if(ret.entry)toast('已撤销，未写入纸面结果。');
  }else {
   ret=ledger.confirm(asset,v);
   if(ret.entry)toast(ret.reused?'本地结果已记录，不会重复执行。':'已写入纸面结果，没有发出交易请求。');
  }
  if(!ret?.entry)fail(ret||{code:'invalid'});
  render();
  const el= k==='paperplan'&&ret?.entry?$('[data-action=paperconfirm][data-v="'+ret.entry.id+'"]'):
    v?$('[data-action='+k+'][data-v="'+v+'"]'):$('[data-action='+k+']');
  (el||$('#body'))?.focus({preventScroll:true});
  return true;
 }
 return false;
 }
 document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!e.defaultPrevented&&!$('dialog').open&&dock){e.preventDefault();dismiss();}});
 function getReplay(){
  const a=now(),z=result;
  if(!z||z.asset!==a.id||!Object.keys(rule).every(k=>rule[k]===z.p[k]))return null;
  const last=z.rows.at(-1);
  return {kind:'replay',id:'replay-'+a.id+'-'+z.calculatedAt.replaceAll(/[^0-9]/g,''),asset:a.id,version:'mock-ohlc-v1',label:a.name+' · 规则回测',sub:z.p.window+' 日均线 · '+z.p.days+' 个合成日 · '+z.p.fee+' bp',snap:z.calculatedAt,from:z.from,to:z.to,days:z.p.days,window:z.p.window,fee:z.p.fee,endRule:last.r,endBase:last.b,ddRule:z.drawdown.r,ddBase:z.drawdown.b};
 }
 return {sync,page,handler,bind:sidebar.bind,getReplay,closePreview:()=>dismiss(false)};
};
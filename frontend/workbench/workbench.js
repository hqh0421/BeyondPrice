
'use strict';
window.MakeWorkBench=function(ctx){
 const {$,E,now,assets,icon,btn,s,store,active,render,toast,dialogUI,getReplay,prefill,openPreview,enter,stop}=ctx;
 const find=id=>assets.find(a=>a.id===id), fmt=v=>Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
 const positive=v=>v>0?'+'+fmt(v):v<0?'−'+fmt(Math.abs(v)):fmt(v);
 const positions=[{asset:'BP01',qty:1200,cost:40.10},{asset:'BTC',qty:.12,cost:80250}];
 const price=a=>Number(a.price.replaceAll(',',''));
 const mock=p=>{const a=find(p.asset),value=p.qty*price(a),basis=p.qty*p.cost;return {a,value,basis,pnl:value-basis,pct:100*(value-basis)/basis,...p};};
 const drafts=new Map(); const draftKey=(asset,tid)=>JSON.stringify([asset,tid??null]);
 let items=[],cursor=0,filterKind='all',opening=null,selected=[],pane='watch',tracked='pending',portfolioMarket='all',onlyMarket='all',previous=null,locked=null,paneHidden=false;
 let fieldFocus=false;
 const pIcon={asset:'layers',report:'file',replay:'clock'};
 const pName={asset:'标的',report:'研报',replay:'已算回测'};
 const control=(action,list,value,label)=>`<div class="rail-segment" aria-label="${label}">${list.map(([k,l])=>`<button type="button" data-action="${action}" data-v="${k}" aria-pressed="${value===k}">${l}</button>`).join('')}</div>`;
 function assetRef(a){
 return {kind:'asset',id:'asset-'+a.id,asset:a.id,label:a.name,version:'sample-v1',snap:a.stamp,sub:a.market+' · '+a.code+(a.empty?' · 缺资料':''),price:a.price,unit:a.unit,empty:!!a.empty};
 }
 function reportRef(a){
 return {kind:'report',id:'report-'+a.id,asset:a.id,label:a.id==='BTC'?'BTC 现货与永续对照':'砚川精工现金流简报',snap:a.refs[0].when,market:a.market,sub:a.name+' · 固定样例 · v1',version:'sample-v1',sources:a.refs.map(r=>({name:r.name,loc:r.loc,when:r.when,text:r.text})),next:a.next};
 }
 function options(){
 const a=now(),r=getReplay();
 return [assetRef(a),...assets.filter(x=>x.id!==a.id).map(assetRef),...(a.refs.length?[reportRef(a)]:[]),...(r?[r]:[])];
 }
 function quote(a,sub=''){
 return `<b>${a.name}</b><span class="obj-sub">${sub||a.code+' · '+a.market}</span>`;
 }
 function objWatch(){
 const a=now(),ids=Array.isArray(store.watch)?store.watch:assets.map(x=>x.id),rows=assets.filter(x=>ids.includes(x.id)&&(onlyMarket==='all'||(onlyMarket==='btc'?x.id==='BTC':x.id!=='BTC')));
 return `<div class="pane-core">
 ${control('wbmarket',[['all','全部'],['a','A 股'],['btc','加密货币']],onlyMarket,'关注市场筛选')}
 <div class="object-column-label"><span>标的 / 样本</span><span>价格 / 变化</span></div>
 <div class="object-rows">${rows.length?rows.map(x=>`<div class="objrow ${x.id===a.id?'is-current':''}">
 <button class="object-enter" data-action="wbasset" data-v="${x.id}" aria-pressed="${x.id===a.id}">${quote(x,x.empty?'缺资料 · '+x.code:'')}</button><span class="objprice"><b>${x.price}</b><small class="${x.empty?'':x.change.startsWith('+')?'rising':'falling'}">${x.empty?'未提供':x.change}</small></span>
 <button type="button" data-action="wbadd" data-v="${x.id}" class="obj-add" aria-label="插入标的 ${x.name}" title="插入到对话">＠</button></div>`).join(''):'<div class="object-empty">没有关注标的。可从观察清单添加。</div>'}</div>
 <div class="object-footer">${btn('propage','管理观察清单','watch','plain','arrow')}<span>无实时数据</span></div></div>`;
 }
 function objPositions(){
 const p=positions.map(mock);
 return `<div class="pane-core"><div class="scope-hint"><strong>只读样例</strong><p>以下持仓为产品演示，与账户连接无关。</p></div>
 <div class="object-column-label"><span>标的 / 数量</span><span>浮动损益</span></div>
 <div class="object-rows">${p.map(v=>`<div class="objrow"><button class="object-enter" data-action="wbasset" data-v="${v.a.id}">${quote(v.a,v.qty+' '+(v.a.id==='BTC'?'BTC':'股'))}</button><span class="objprice"><b class="${v.pnl>0?'rising':'falling'}">${positive(v.pnl)}</b><small>${v.a.unit}</small></span><button type="button" data-action="wbadd" data-v="${v.a.id}" class="obj-add" aria-label="插入标的 ${v.a.name}" title="插入到对话">＠</button></div>`).join('')}</div>
 <div class="object-footer">${btn('propage','查看样例资产总览','portfolio','plain','arrow')}</div></div>`;
 }
 function objTrack(){
 const a=now(),r=(store.reviews||[]).filter(x=>x.asset===a.id&&!!x.done===(tracked==='done'));
 return `<div class="pane-core">${control('wbtracked',[['pending','待核对'],['done','已核对']],tracked,'研究跟踪筛选')}
 ${r.length?`<div class="track-rows">${r.map(x=>`<article><small>${E(x.stamp)}</small><p>${E(x.text)}</p><div class="preview-actions">${store.threads.some(t=>t.id===x.thread&&t.asset===x.asset)?btn('wbtrackopen','回原对话',x.id,'outline','msg'):'<span class="pill">原会话已删除或不可用</span>'}</div></article>`).join('')}</div>`:'<div class="object-empty"><b>还没有'+(tracked==='done'?'已核对':'待核对')+'的记录</b><p>回答下方的「存复盘」会把核对条件放到这里。</p></div>'}
 <div class="object-footer">${btn('propage','打开研究日志','journal','plain','arrow')}</div></div>`;
 }
 function panel(){
 if(s.tier!=='desk'||s.page!=='chat')return '';
 const a=now();
 if(paneHidden)return `<button type="button" class="object-folded" data-action="wbpanefold" aria-label="展开研究对象窗" title="展开研究对象窗">${icon('rail',17)}</button>`;
 return `<aside class="object-pane" aria-label="研究对象窗"><div class="objects-head"><div><div class="eyebrow">WORKBENCH</div><h2>研究对象</h2></div><button type="button" class="square" data-action="wbpanefold" aria-label="收起研究对象窗" title="收起研究对象窗">${icon('rail',17)}</button></div>
 <div class="subject-card"><div class="subject-top"><span class="mini-icon">${icon('layers',15)}</span><span>${quote(a,a.market+' / '+a.code)}</span><span class="chip-status">${a.empty?'缺资料':'可核对'}</span></div>
 <div class="scope-buttons">${btn('wblock',locked?'解除冻结':'冻结对象',undefined,'outline','layers')}${previous?btn('wbprevious','返回 '+find(previous).name,undefined,'plain','arrow'):''}</div>
 ${locked?'<p class="scope-note">对象已冻结。切换前请先解除。<br>'+E(locked.snap)+'</p>':''}</div>
 ${control('wbpane',[['watch','关注标的'],['positions','样例持仓'],['track','研究跟踪']],pane,'对象窗分组')}
 ${pane==='watch'?objWatch():pane==='positions'?objPositions():objTrack()}
 </aside>`;
 }
 function portfolio(){
 const names=[['CNY','A 股 · 人民币'],['USD','加密货币 · 美元']];
 const records=positions.map(mock);
 return `<section class="pro-wrap holdings"><div class="pro-title"><div class="eyebrow">Portfolio · 只读演示</div><h1>样例资产</h1><p>只展示固定样例。没有实际账户、现金余额或持仓同步，不将不同币种相加。</p></div>
 <div class="portfolio-chips">${names.map(([u,name])=>{const rows=records.filter(r=>r.a.unit===u),value=rows.reduce((n,r)=>n+r.value,0),p=rows.reduce((n,r)=>n+r.pnl,0);
 return `<section class="pro-card"><div class="pro-row"><h2>${name}</h2><span class="pill">合成</span></div><span class="sub">样例持仓市值 · 不含现金</span><div class="money-value">${fmt(value)} <small>${u}</small></div>
 <span class="pnl-text ${p>0?'rising':'falling'}">${positive(p)} ${u}</span> <small>浮动损益</small></section>`;}).join('')}</div>
 <section class="pro-card holding-table"><div class="pro-row"><h2>持仓记录</h2>${control('wbportfolio',[['all','全部'],['CNY','A 股'],['USD','加密货币']],portfolioMarket,'持仓市场分组')}</div>
 <div class="holding-scroll"><table class="data-grid"><thead><tr><th>标的</th><th>数量</th><th>样例成本价</th><th>样例现价</th><th>市值</th><th>浮动损益</th></tr></thead>
 <tbody>${records.filter(r=>portfolioMarket==='all'||portfolioMarket===r.a.unit).map(r=>`<tr><th scope="row">${btn('wbasset','研究 '+r.a.name,r.a.id,'plain','arrow')}<small>${r.a.code} · ${r.a.unit}</small></th><td>${r.qty}</td><td>${fmt(r.cost)}</td><td>${r.a.price}</td><td>${fmt(r.value)}</td>
 <td><span class="${r.pnl>0?'rising':'falling'}">${positive(r.pnl)}（${positive(r.pct)}%）</span></td></tr>`).join('')}</tbody></table></div>
 <p class="sub">成本仅为预置演示输入。损益按同标的同币种样例价格计算，不含税费；不提供数字以外的仓位建议。</p></section></section>`;
 }
 function tokenButton(r,j,canRemove){
 const prior=r.kind==='replay'&&(canRemove?getReplay()?.id!==r.id:r.previous);
 return `<span class="context-token"><button data-action="wbitem" data-v="${E(r.id)}" title="查看冻结的${pName[r.kind]}资料">${icon(pIcon[r.kind],13)}<span>${E(r.label)}</span>${r.kind==='replay'?`<small class="wb-fee">${r.fee} bp</small>${prior?'<small class="wb-previous">旧快照</small>':''}`:''}</button>${canRemove?`<button class="remove-token" data-action="wbremove" data-v="${j}" aria-label="移除 ${E(r.label)}">${icon('close',13)}</button>`:''}</span>`;
 }
 function tokens(){return selected.map((r,i)=>tokenButton(r,i,true)).join('');}
 function pinned(r){
 if(!r?.length)return '';
 return `<div class="referenced-context" aria-label="随问题冻结的研究上下文">${r.map((obj,i)=>tokenButton(obj,i,false)).join('')}</div>`;
 }
 function composerAddon(){
 const desk=s.tier==='desk';
 return `<div id="wb-context-row" ${desk||selected.length?'':'hidden'}><div id="wb-tokens" aria-label="已加入草稿的对象">${tokens()}</div>
 ${desk?'<button type="button" id="wb-insert" data-action="wbpicker" class="plain" aria-label="添加研究对象（@）" aria-expanded="false" aria-controls="wb-picker">＠ 添加对象</button>':''}</div>
 <div id="wb-picker" class="context-picker" hidden></div>`;
 }
 function refreshTokens(){
 const node=$('#wb-tokens');if(node)node.innerHTML=tokens();
 const row=$('#wb-context-row');if(row)row.hidden=!(s.tier==='desk'||selected.length);
 const send=$('[data-action=send]');if(send)send.disabled=!!s.jobs||!s.draft.trim();
 }

 function caretMention(input){
 const end=input.selectionStart??input.value.length,tail=input.value.slice(0,end),m=tail.match(/@([^@\s]{0,32})$/);
 return m?{from:end-m[0].length,to:end,q:m[1],type:'mention'}:null;
 }
 function hidePicker(){
 opening=null;items=[];const n=$('#wb-picker');if(n)n.hidden=true;
 $('#wb-insert')?.setAttribute('aria-expanded','false');
 $('#ask')?.removeAttribute('aria-activedescendant');
 $('#ask')?.removeAttribute('aria-controls');
 $('#ask')?.removeAttribute('aria-autocomplete');
 }
 function resultRows(){
 const text=(opening?.q||'').trim().toLowerCase();
 items=options().filter(o=>(filterKind==='all'||filterKind===o.kind)&&(!text||[o.label,o.asset,o.sub,pName[o.kind]].join(' ').toLowerCase().includes(text)));
 cursor=Math.max(0,Math.min(cursor,items.length-1));
 const node=$('#wb-picker-options');if(!node)return;
 node.innerHTML=items.length?items.map((o,i)=>`<button type="button" role="option" class="picker-choice" id="objchoice-${i}" aria-selected="${i===cursor}" data-action="wbpick" data-v="${i}"><span class="mini-icon">${icon(pIcon[o.kind],15)}</span><span class="picker-label"><b>${E(o.label)}</b><small>${E(o.sub)}</small></span><span class="ref-kind">${pName[o.kind]}</span></button>`).join(''):'<p class="object-empty">没有匹配的可用对象。回测需先实际计算，且参数未改。</p>';
 }
 function markChoice(scroll=false){
 const rows=[...document.querySelectorAll('.picker-choice')];
 rows.forEach((r,i)=>r.setAttribute('aria-selected',i===cursor?'true':'false'));
 const f=opening?.type==='button'?$('#wb-filter'):$('#ask');if(items.length)f?.setAttribute('aria-activedescendant','objchoice-'+cursor);else f?.removeAttribute('aria-activedescendant');
 if(scroll)rows[cursor]?.scrollIntoView({block:'nearest'});
 }
 function showPicker(initial=false){
 const n=$('#wb-picker');if(!n||!opening||s.tier!=='desk')return;
 n.hidden=false;
 const primary=opening.type==='button';
 if(initial||!$('#wb-picker-options')){
 n.innerHTML=`<div class="picker-head"><div><b>加入研究对象</b><small>只列当前可核对的样本</small></div><button class="square" data-action="wbcancel" aria-label="关闭对象选择">${icon('close',16)}</button></div>
 ${primary?'<input type="search" id="wb-filter" placeholder="名称、代码或类型" aria-label="搜索研究对象" aria-controls="wb-picker-options">':''}
 <div id="wb-picker-kind">${control('wbkind',[['all','全部'],['asset','标的'],['report','研报'],['replay','回测']],filterKind,'引用对象类型')}</div>
 <div id="wb-picker-options" role="listbox" aria-label="可引用对象"></div><div class="picker-foot">↑ ↓ 选择 · Enter 加入 · Esc 取消</div>`;
 if(primary){
 const q=$('#wb-filter');q.value=opening.q;q.oninput=()=>{if(opening){opening.q=q.value;cursor=0;resultRows();markChoice();}};
 q.onkeydown=e=>key(e);q.focus({preventScroll:true});
 }}
 $('#wb-insert')?.setAttribute('aria-expanded','true');if(!primary){$('#ask')?.setAttribute('aria-autocomplete','list');$('#ask')?.setAttribute('aria-controls','wb-picker-options');}
 resultRows();markChoice();
 }
 function onInput(q){
 if(s.tier!=='desk')return;
 const at=caretMention(q);
 if(at){if(!opening||opening.type!=='mention')filterKind='all';const fresh=opening?.type!=='mention';opening=at;cursor=0;showPicker(fresh);}
 else if(opening?.type==='mention')hidePicker();
 }
 function choose(o){
 if(!o)return;
 const q=$('#ask'),at=opening?.type==='mention'?opening:null;
 if(at){s.draft=s.draft.slice(0,at.from)+s.draft.slice(at.to);if(q)q.value=s.draft;}
 if(!selected.some(v=>v.id===o.id)){
  if(selected.length>=5){toast('最多加入五项。可移除一项再试。');return;}
  selected.push({...o});
 }
 hidePicker();refreshTokens();q?.focus({preventScroll:true});
 if(at)q?.setSelectionRange(at.from,at.from);
 if(o.asset!==now().id)toast('已加入其他标的，仅供查看；切到对应标的后再据此提问。');
 }
 function key(e){
 if(!opening||e.isComposing||e.keyCode===229)return false;
 if(e.key==='Escape'){e.preventDefault();hidePicker();$('#ask')?.focus({preventScroll:true});return true;}
 if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();cursor=Math.max(0,Math.min(items.length-1,cursor+(e.key==='ArrowDown'?1:-1)));markChoice(true);return true;}
 if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();choose(items[cursor]);return true;}
 return false;
 }
 function rebind(){if(opening&&s.tier==='desk'&&$('#ask'))showPicker(true);}
 function replyKind(refs,a,text){
 if(!refs.length)return null;
 if(refs.some(v=>v.asset!==a.id))return 'wrongscope';
 if(refs.some(v=>v.kind==='replay')&&/回测|比较|结果|回撤|规则|总结|怎么看/.test(text))return 'replay-ref';
 if(refs.some(v=>v.kind==='report')&&/这份|概括|研报|总结|怎么看|材料/.test(text))return 'report-ref';
 return null;
 }
 function reply(m,a){
 if(m.topic==='wrongscope')return '<h2>附带的对象与当前标的不一致</h2><p>我不会把别的标的当成当前证据。可查看引用，或返回关注标的进入相应对象后再提问。</p>';
 if(m.topic==='replay-ref'){
 const r=m.refs?.find(x=>x.kind==='replay'&&x.asset===a.id);
 if(!r)return '';
 return `<h2>这次固定样本回测说明了什么？</h2>${r.previous?'<p><strong>旧快照。</strong> 引用的是先前已算版本，当前参数已不是这个结果；本轮没有重算。</p>':''}<p>${E(r.from)} 至 ${E(r.to)}，${r.days} 个合成日、${r.window} 日均线、单次切换成本 ${r.fee} bp。规则模拟期末净值 ${fmt(r.endRule)}，持有基准 ${fmt(r.endBase)}，两者都从 100 起算。</p>
 <p>本次收盘最大回撤估计：规则 ${(r.ddRule*100).toFixed(2)}%，基准 ${(r.ddBase*100).toFixed(2)}%。这是对规则行为的观察，不是真实业绩或未来承诺。</p>`;
 }
 if(m.topic==='report-ref'){
 const r=m.refs?.find(x=>x.kind==='report'&&x.asset===a.id);
 if(!r)return '';
 return `<h2>研报先看依据，再看局限</h2><p>这是 ${E(r.label)} 的固定样例，并非实时研究。${a.fact}</p><p>${a.counter}</p><p><strong>下一步核对：</strong>${E(r.next)}</p>`;
 }
 return '';
 }
 function stage(){
 drafts.delete(draftKey(s.asset,s.active[s.asset]));const current=getReplay();const refs=selected.map(x=>x.kind==='replay'?{...x,previous:current?.id!==x.id}:{...x});selected=[];hidePicker();return refs;
 }
 function switchAsset(id){
 if(id===s.asset)return true;
 if(s.tier==='desk'&&locked&&locked.asset!==id){toast('工作台已冻结 '+locked.label+'。先解除冻结，再切换标的。');return false;}
 if(locked&&id!==locked.asset)locked=null;
 previous=s.asset;drafts.set(draftKey(s.asset,s.active[s.asset]),{text:s.draft,refs:selected.slice()});
 const d=drafts.get(draftKey(id,Object.hasOwn(s.active,id)?s.active[id]:store.threads.find(t=>t.asset===id)?.id));s.draft=d?.text||'';selected=d?.refs?.slice()||[];
 hidePicker();return true;
 }
 function hasDraft(assetId,id){const d=assetId===s.asset&&id===s.active[assetId]?{text:s.draft,refs:selected}:drafts.get(draftKey(assetId,id));return !!(d?.text?.trim()||d?.refs?.length);}
 function forgetDraft(assetId,id){drafts.delete(draftKey(assetId,id));}
 function changeThread(id){if((s.active[s.asset]??null)===(id??null))return;drafts.set(draftKey(s.asset,s.active[s.asset]),{text:s.draft,refs:selected.slice()});const d=drafts.get(draftKey(s.asset,id));s.draft=d?.text||'';selected=d?.refs?.slice()||[];hidePicker();}
 function getItem(id){
 for(const o of [...selected,...(active()?.log||[]).flatMap(m=>Array.isArray(m.refs)?m.refs:[])])if(o.id===id)return o;
 return null;
 }
 function showItem(o){
 if(!o)return;
 let block=`<p class="sub">${E(o.sub)}<br>${E(o.snap??'')}</p>`;
 if(o.kind==='asset')block+=`<div class="review-row"><h3>样本价格</h3><p>${o.empty?'没有可核对的报价':E(o.price)+' '+E(o.unit)}</p></div>`;
 if(o.kind==='report')block+=o.sources.map((r,i)=>`<article class="review-row"><h3>原文 ${i+1} · ${E(r.name)}</h3><small>${E(r.loc)} · ${E(r.when)}</small><p>${E(r.text)}</p></article>`).join('');
 if(o.kind==='replay')block+=`<div class="review-row"><h3>冻结的已算回测</h3><p>${E(o.from)} 至 ${E(o.to)} · ${o.days} 个合成日 · ${o.window} 日均线 · 切换成本 ${o.fee} bp</p><p>期末净值（初始 100）：规则 ${fmt(o.endRule)} / 持有基准 ${fmt(o.endBase)}。这不是投资业绩。</p></div>`;
 dialogUI(pName[o.kind]+' · '+o.label,block);
 }
 function handler(k,v){
 const redraw=()=>render();
 if(k==='wbpane'&&['watch','positions','track'].includes(v)){pane=v;redraw();$('[data-action=wbpane][data-v='+v+']')?.focus({preventScroll:true});return true;}
 if(k==='wbpanefold'){paneHidden=!paneHidden;redraw();$('[data-action=wbpanefold]')?.focus({preventScroll:true});return true;}
 if(k==='wbtracked'){tracked=v;redraw();return true;}
 if(k==='wbmarket'){onlyMarket=v;redraw();return true;}
 if(k==='wbportfolio'){portfolioMarket=v;redraw();return true;}
 if(k==='wbasset'){enter(v);return true;}
 if(k==='wbprevious'){if(previous)enter(previous);return true;}
 if(k==='wblock'){const a=now();locked=locked?null:{asset:a.id,label:a.name,snap:a.stamp};redraw();$('[data-action=wblock]')?.focus({preventScroll:true});return true;}
 if(k==='wbadd'){const a=find(v);if(a)choose(assetRef(a));return true;}
 if(k==='wbremove'){selected=selected.filter((_,i)=>i!==+v);refreshTokens();$('#ask')?.focus({preventScroll:true});return true;}
 if(k==='wbpicker'){if(s.tier==='desk'){if(opening){hidePicker();$('#ask')?.focus();}else{opening={type:'button',q:''};cursor=0;filterKind='all';showPicker(true);}}return true;}
 if(k==='wbcancel'){hidePicker();$('#ask')?.focus();return true;}
 if(k==='wbkind'&&opening){
 filterKind=v;cursor=0;$('#wb-picker-kind').innerHTML=control('wbkind',[['all','全部'],['asset','标的'],['report','研报'],['replay','回测']],filterKind,'引用对象类型');
 resultRows();markChoice();(opening.type==='button'?$('#wb-filter'):$('#ask'))?.focus({preventScroll:true});return true;
 }
 if(k==='wbpick'){choose(items[+v]);return true;}
 if(k==='wbitem'){showItem(getItem(v));return true;}
 if(k==='wbtrackopen'){const r=store.reviews?.find(x=>x.id===v);if(r)enter(r.asset,r.thread,r.answer);return true;}
 return false;
 }
 return {panel,panelVisible:()=>!paneHidden,portfolio,composerAddon,onInput,key,rebind,handler,switchAsset,changeThread,hasDraft,forgetDraft,stage,replyKind,reply,pinned,closePicker:hidePicker};
};
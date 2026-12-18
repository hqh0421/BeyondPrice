'use strict';
window.MakeResearchConnections=function({body}){
 const regions={global:'全球站', 'us-au':'美国 / 澳大利亚站', eea:'欧洲经济区站'};
 const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 let list=[], selected='', editing='', notice='', balance=null, busy=null, provider='okx', ready=false;
 const slot=()=>body.querySelector('[data-account-live]');
 const active=()=>list.find(a=>a.id===selected);
 const button=(action,label,primary=false)=>'<button type="button" data-conn-action="'+action+'"'+(primary?' class="primary"':'')+(busy?' disabled':'')+'>'+label+'</button>';
 function paint(focus){
  const out=slot();if(!out)return;
  body.querySelectorAll('[data-conn-provider]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.connProvider===provider)));
  if(provider==='hithink'){
   out.innerHTML='<h2>同花顺</h2><div class="conn-stage"><h3>A 股行情来源，不是券商账户</h3><p>此处不会读取或管理 A 股资金、持仓或订单；行情 API 配置仍属于数据来源。</p></div>';return;
  }
  const account=active();
  const rows=list.map(a=>'<button type="button" class="conn-account" data-conn-id="'+esc(a.id)+'" aria-pressed="'+(a.id===selected)+'"'+(busy?' disabled':'')+'><b>'+esc(a.label)+'</b><small>'+esc(regions[a.region]||(a.managed?'启动配置':'—'))+' · 只读</small></button>').join('');
  let html='<div class="conn-meta"><h2>OKX 账户</h2><div class="conn-actions">'+(ready?button('add','＋ 添加账户',true):button('reload','重新读取'))+'</div></div><p class="conn-subtext">账户和公共行情分开。新增账户仅在本机服务运行期间保留，刷新页面不丢，重启服务后需要重新录入。</p>';
  html+=rows?'<div class="conn-accounts" aria-label="已配置账户">'+rows+'</div>':(!editing?'<div class="conn-stage"><h3>'+(busy?'正在读取账户列表…':'没有可显示的账户')+'</h3><p>使用专用 Read 密钥添加账户，分别读取各账户余额。</p></div>':'');
  if(editing==='add'||editing==='replace'||editing==='rename'){
   const current=editing==='add'?null:account;
   html+='<form class="conn-stage conn-editor" data-conn-editor autocomplete="off"><h3>'+({add:'添加只读账户',replace:'替换只读密钥',rename:'重命名账户'}[editing])+'</h3><label>账户名称<input name="label" maxlength="40" required value="'+esc(current?.label||'')+'"></label>';
   if(editing!=='rename')html+='<label>注册站点<select name="region">'+Object.entries(regions).map(([key,value])=>'<option value="'+key+'"'+(key===current?.region?' selected':'')+'>'+value+'</option>').join('')+'</select></label>'+[['api_key','API Key'],['api_secret','Secret Key'],['passphrase','Passphrase']].map(([key,label])=>'<label>'+label+'<input type="password" autocomplete="new-password" name="'+key+'" maxlength="256" required spellcheck="false"></label>').join('')+'<p>仅填 Read 权限密钥。保存不会向 OKX 查询；读取余额时服务端会先核验权限。</p>';
   html+='<div class="conn-actions"><button type="submit" class="primary"'+(busy?' disabled':'')+'>保存</button>'+button('cancel','取消')+'</div></form>';
  }else if(account){
   html+='<div class="conn-stage"><h3>'+esc(account.label)+'</h3><p>'+(editing==='remove'?'只移除本机连接，不影响交易所账户或密钥。':'点击后才会查询这个账户的 BTC / USDT 余额。')+'</p><div class="conn-actions">'+(editing==='remove'?button('confirm','确认移除',true)+button('cancel','取消'):button('read','读取只读余额',true)+(account.managed?'':button('rename','重命名')+button('replace','替换密钥')+button('remove','移除')) )+'</div></div>';
  }
  if(balance&&!editing)html+='<div class="conn-results"><div class="conn-result-head"><b>'+esc(account?.label)+' · 余额</b><small>读取于 '+esc(balance.retrieved_at)+'</small></div>'+(balance.balances.length?'<div class="conn-scroll"><table><thead><tr><th scope="col">币种</th><th scope="col">权益</th><th scope="col">可用</th></tr></thead><tbody>'+balance.balances.map(b=>'<tr><th scope="row">'+esc(b.currency)+'</th><td>'+esc(b.equity)+'</td><td>'+esc(b.available)+'</td></tr>').join('')+'</tbody></table></div>':'<p>未返回 BTC 或 USDT 记录，不代表账户资产为零。</p>')+'</div>';
  html+='<p class="conn-status conn-subtext" role="status" aria-live="polite">'+esc(notice)+'</p>';
  out.innerHTML=html;if(focus)out.querySelector(focus)?.focus({preventScroll:true});
 }
 async function call(path,payload){
  if(busy)return;
  const job=busy=new AbortController(), id=selected;
  const reading=path==='query'; if(reading)balance=null;
  notice=reading?'正在校验只读权限并查询余额…':payload?'正在保存…':'';
  paint();
  try{
   const r=await fetch('/api/v1/live/'+path,{mode:'same-origin',credentials:'same-origin',cache:'no-store',redirect:'error',signal:job.signal,...(payload?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)}:{})});
   if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
   const data=await r.json();if(busy!==job||!slot())return;
   if(reading){
    if(data.account_id!==id||data.source!=='OKX_ACCOUNT_READ_ONLY'||data.simulated!==false||typeof data.retrieved_at!=='string'||!Array.isArray(data.balances)||data.balances.length>2||!data.balances.every(b=>['BTC','USDT'].includes(b?.currency))||new Set(data.balances.map(b=>b.currency)).size!==data.balances.length)throw Error();
    balance=data;notice='已读取当前账户。';
   }else{
    if(!Array.isArray(data.accounts)||data.volatile!==true)throw Error();
    const added=payload?.action==='add'&&data.accounts.find(x=>!list.some(y=>y.id===x.id));
    list=data.accounts; selected=added?.id||(active()?selected:list[0]?.id||'');editing='';ready=true;
    if(payload){balance=null;notice=payload.action==='remove'?'已移除本机连接。':'已保存。未向交易所验证连接。';}
   }
  }catch(e){if(job===busy)notice=e.message==='429'?'查询太频繁，稍后再试。':reading?'未能读取，核对站点、Read 权限和网络。':payload?'未确认保存。核对字段，密钥需要重新输入。':'未能读取本机账户列表。';}
  finally{if(busy===job){busy=null;paint(reading?'[data-conn-action="read"]':editing?'[name="label"]':payload?'[data-conn-action="add"]':null);}}
 }
 function draw(){
  body.innerHTML='<section class="connections-page"><header class="pro-title"><h1 id="page-title">账户连接</h1><p class="sub">在此添加、切换和管理账户。</p></header><div class="conn-layout"><aside class="conn-list" aria-label="平台"><h2>平台</h2><button type="button" class="conn-choice" data-conn-provider="okx"><b>OKX</b></button><button type="button" class="conn-choice" data-conn-provider="hithink"><b>同花顺</b></button></aside><section class="conn-main" data-account-live aria-label="账户管理"></section></div></section>';
  paint();if(!ready&&!busy)void call('accounts');
 }
 document.addEventListener('click',e=>{const to=e.target.closest('[data-account-target]')?.dataset.accountTarget;if(['okx','hithink'].includes(to))provider=to;},true);
 body.addEventListener('click',e=>{
  const b=e.target.closest('button');if(!b||!slot()||busy)return;
  if(b.dataset.connProvider){provider=b.dataset.connProvider;editing='';balance=null;notice='';paint();return;}
  if(b.dataset.connId&&list.some(a=>a.id===b.dataset.connId)){selected=b.dataset.connId;editing='';balance=null;notice='';paint('[aria-pressed="true"].conn-account');return;}
  const action=b.dataset.connAction;
  if(action==='read'&&active())void call('query',{action:'okx_balance',account_id:selected});
  else if(action==='confirm'&&active()&&!active().managed&&editing==='remove')void call('accounts',{action:'remove',id:selected});
  else if(action==='reload')void call('accounts');
  else if(action==='cancel'){editing='';paint('[data-conn-action="add"]');}
  else if(action==='add'||(['replace','rename','remove'].includes(action)&&active()&&!active().managed)){editing=action;balance=null;notice='';paint(action==='remove'?'[data-conn-action="cancel"]':'[name="label"]');}
 });
 body.addEventListener('keydown',e=>{if(e.key==='Escape'&&slot()&&editing&&!busy){e.preventDefault();editing='';paint('[data-conn-action="add"]');}});
 body.addEventListener('submit',e=>{
  const f=e.target.closest('[data-conn-editor]');if(!f)return;e.preventDefault();
  if(busy||!['add','replace','rename'].includes(editing))return;
  const values=Object.fromEntries(new FormData(f));
  f.querySelectorAll('[type=password]').forEach(x=>x.value='');
  void call('accounts',{action:editing,...(editing==='add'?{}:{id:selected}),...values});
 });
 new MutationObserver(()=>{if(!slot()&&(ready||busy||editing)){busy?.abort();busy=null;ready=false;editing='';list=[];balance=null;notice='';}}).observe(body,{childList:true,subtree:true});
 return {draw};
};

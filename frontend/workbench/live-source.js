import {txt as esc} from '/view.js';

const q=(root,selector)=>root.querySelector(selector);
const val=x=>x==null?'—':esc(x);
const marketList=(rows,a,b)=>{
 const sample=rows.slice(-30);
 return `<div class="live-table"><table><thead><tr><th>时间或交易日</th><th>收盘</th></tr></thead><tbody>${sample.map(r=>`<tr><td>${val(r[a])}</td><td>${val(r[b])}</td></tr>`).join('')}</tbody></table></div>`;
};
let dialog, opener, task, sequence=0;

async function request(path,body,signal){
 const init={credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal};
 if(body!==undefined)Object.assign(init,{method:'POST',body:JSON.stringify(body),headers:{'Content-Type':'application/json'}});
 const response=await fetch('/api/v1/live/'+path,init);
 let value;try{value=await response.json();}catch{throw Error('本机服务未给出有效回复。');}
 if(!response.ok)throw Error(typeof value.message==='string'?value.message:'官方接口暂未返回数据。');
 return value;
}
function draw(action,value){
 if(action==='okx_balance'){
  if(!Array.isArray(value.balances))throw Error('账户回执不完整。');
  return `<h3>OKX ${value.simulated?'模拟盘':'实盘账户'} · 只读余额</h3><p class="sub">取数 ${val(value.retrieved_at)}。不保存、不计算跨币种总额。</p><div class="live-table"><table><thead><tr><th>币种</th><th>权益</th><th>可用</th></tr></thead><tbody>${value.balances.map(x=>`<tr><td>${val(x.currency)}</td><td>${val(x.equity)}</td><td>${val(x.available)}</td></tr>`).join('')}</tbody></table></div>`;
 }
 if(value.synthetic!==false)throw Error('未得到真实行情标记，停止展示。');
 if(action==='btc_spot'){
  if(!Array.isArray(value.bars))throw Error('官方返回的现货小时线不完整。');
  const t=value.bars[0]||{},f='end_at' in t?'end_at':'bar_end_at';
  const stale=value.freshness!=='fresh'?' · 数据偏旧':'';
  return `<h3>OKX · BTC/USDT 现货 · 已收盘小时线${stale}</h3><p class="sub">最近收线 ${val(value.latest_closed_at)}；本机取数 ${val(value.retrieved_at)}。不与永续或 USD 报价混用。${value.provider_endpoint==='history-candles'?'本次使用 OKX 同场所历史接口。':''}</p>${value.gaps?.length?'<p>数据有缺口，不计算整段涨跌。</p>':''}${marketList(value.bars,f,'close')}`;
 }
 const head=`<h3>同花顺官方行情 · ${val(value.instrument_id)} · CNY</h3><p class="sub">提供方批次时间 ${val(value.provider_batch_at)}；本机取数 ${val(value.received_at)}。批次时间不是单只股票更新时间。</p>`;
 if(action==='a_quote')return head+(value.quote_state==='no_quote'
   ?'<p>官方这次没有返回最近价。不会拿昨收或样例填空。</p>'
   :`<p>最近价：<strong>${val(value.last_price)} 元</strong></p><p class="sub">不推断这条价格是实时、停牌或当日收盘。</p>`);
 if(!Array.isArray(value.items))throw Error('日线回执不完整。');
 const dateKey='trading_date';
 const row=value.items[0]||{};
 return head+'<p class="sub">不复权日线；仅取已过去的交易日期，未证明逐条在历史时点可用。</p>'+marketList(value.items,dateKey,'close' in row?'close':'close_price');
}
function mount(){
 dialog=document.createElement('dialog');dialog.id='live-source-dialog';dialog.setAttribute('aria-labelledby','live-source-title');
 dialog.innerHTML=`<div class="live-source-head"><div><h2 id="live-source-title">真实数据与账户</h2><p class="sub">按按钮才向对应官方接口取数。价格与账户分开，不会下单。</p></div><button type="button" data-live="close" aria-label="关闭真实数据">×</button></div>
 <div class="live-source-body"><p id="live-connections" class="sub"></p><label for="live-symbol">A 股代码（含交易所）</label><input id="live-symbol" maxlength="9" value="600519.SH">
 <div class="live-buttons"><button data-live="a_quote" type="button">取 A 股报价</button><button data-live="a_daily" type="button">取 A 股日线</button><button data-live="btc_spot" type="button">取 BTC/USDT 小时线</button><button data-live="okx_balance" type="button">读 OKX 账户余额</button></div>
 <p role="status" id="live-status"></p><div id="live-result"></div></div>`;
 document.body.append(dialog);
 dialog.addEventListener('close',()=>{task?.abort();sequence++;q(dialog,'#live-result').replaceChildren();if(opener?.isConnected)opener.focus();else document.querySelector('[data-action=live-source]')?.focus();});
 dialog.addEventListener('click',async e=>{
  const action=e.target.closest('button[data-live]')?.dataset.live;
  if(!action)return;
  if(action==='close'){dialog.close();return;}
  const output=q(dialog,'#live-result'), status=q(dialog,'#live-status');
  const symbol=q(dialog,'#live-symbol').value.trim().toUpperCase();
  const hasSymbol=action==='a_quote'||action==='a_daily';
  output.replaceChildren();
  if(hasSymbol&&!/^\d{6}\.(SH|SZ)$/.test(symbol)){status.textContent='请输入带交易所的 6 位 A 股代码。';return;}
  task?.abort();task=new AbortController();const ticket=++sequence;
  status.textContent='正在查询对应的官方只读接口…';
  try{
   const data=await request('query',hasSymbol?{action,symbol}:{action},task.signal);
   if(ticket!==sequence||!dialog.open)return;
   const cached=data.stale===true&&data.fallback_source==='last_good_memory';
   output.innerHTML=(cached?`<p class="warn">主源暂不可用，以下是此前取到的真实数据，不是实时行情。原取数：${val(data.received_at??data.retrieved_at)}</p>`:'')+draw(action,data);
   status.textContent=cached?'已回退至同标的旧数据。':data.capture_unavailable?'已取数；本机行情留存暂不可用。':(data.capture_id?'已取数，并按本机设置留存。':'已取数；不留存到本机库。');
  }catch(e){if(ticket===sequence&&dialog.open)status.textContent=e.message||'查询未完成。';}
 });
}
document.addEventListener('click',async e=>{
 const button=e.target.closest('[data-action=live-source]');
 if(!button)return;
 if(!dialog)mount();
 if(dialog.open)return;
 opener=button;task?.abort();task=new AbortController();const ticket=++sequence;
 q(dialog,'#live-status').textContent='';q(dialog,'#live-connections').textContent='正在读取本机配置…';
 dialog.showModal();
 try{
  const s=await request('status',undefined,task.signal);
  if(ticket!==sequence||!dialog.open)return;
  q(dialog,'#live-connections').textContent=[
   '同花顺行情：'+(s.hithink_market?'已配置，待取数':'未配置'),
   'A 股券商持仓：未接（行情 Key 不含这项权限）',
   'OKX 公开行情：'+(s.okx_public?'已启用':'未启用'),
   'OKX 账户：'+(s.okx_read_account?'已配置，读取时核验只读权限':'缺少专用只读配置')
  ].join('；');
 }catch(e){if(ticket===sequence&&dialog.open)q(dialog,'#live-connections').textContent='暂时读不到本机连接状态。';}
});

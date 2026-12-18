(() => {
 'use strict';
 const lang=document.documentElement.lang;
 const t=(zh,en)=>lang==='en-US'?en:zh;
 const names={
  broad_usd:t('广义美元指数','Broad U.S. dollar index'),
  us_real_10y:t('美国 10 年期实际利率','U.S. 10-year real yield'),
  usd_cny:t('美元兑人民币','USD/CNY')
 };
 const units={
  index_jan_2006_100:t('2006 年 1 月 = 100','January 2006 = 100'),
  percent:'%',
  cny_per_usd:t('人民币 / 美元','CNY per USD')
 };
 const approvedUrls={
  broad_usd:'https://www.federalreserve.gov/releases/h10/current/',
  us_real_10y:'https://home.treasury.gov/resource-center/data-chart-center/interest-rates/TextView?type=daily_treasury_real_yield_curve',
  usd_cny:'https://www.federalreserve.gov/releases/h10/current/'
 };
 const statusNames={missing:t('缺少有效观测值','No valid observation'),unavailable:t('当次读取不可用','Unavailable'),stale:t('观测日期较早','Older observation')};
 const note=t('最新公布的日度背景，不是实时汇率，不作为个股估值、市场情绪评分或买卖信号。各指标的观察日期可能不同。','Latest published daily context, not a live FX quote, valuation input, sentiment score, or trading signal. Observation dates may differ.');
 const caption=t('美联储 H.10 的人民币参考为人民币/美元，非离岸 CNH 或人民银行中间价。','Fed H.10 USD/CNY is CNY per USD; not offshore CNH or the PBOC central parity.');
 const el=(tag,word)=>{const d=document.createElement(tag);if(word!==undefined)d.textContent=word;return d;};
 function mount(node){
  node.dataset.globalMounted='true';
  let active=false;
  const panel=el('details');
  panel.className='pro-card bp-global-context';
  const title=el('summary',t('全球宏观背景','Global macro context'));
  const text=el('p',note);text.className='sub';
  const result=el('div'); result.setAttribute('aria-live','polite');
  const button=el('button',t('读取公开数据','Read public data'));button.className='outline';button.type='button';
  const context=el('p',caption);context.className='sub';panel.append(title,text,context,button,result);node.append(panel);
  button.addEventListener('click',async()=>{
   if(active)return;
   active=true;button.disabled=true;result.textContent=t('正在读取…','Loading…');
   try {
    const r=await fetch('/api/v1/global-context',{credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(18000)});
    if(!r.ok)throw Error();
    const d=await r.json();
    if(d?.scope!=='local_latest_observations'||!Array.isArray(d.series)||d.series.length!==3||new Set(d.series.map(x=>x?.id)).size!==3)throw Error();
    if(!node.isConnected)return;
    const list=el('ul');
    for(const item of d.series){
     if(!Object.hasOwn(names,item?.id)||!Object.hasOwn(units,item.unit)||approvedUrls[item.id]!==item.source_url)throw Error();
     const row=el('li'),a=el('a',names[item.id]);a.href=approvedUrls[item.id];a.target='_blank';a.rel='noopener noreferrer';
     row.append(a);
     const usable= ['available','stale'].includes(item.status)&&typeof item.value==='string'&&/^-?[0-9]{1,5}(\.[0-9]{1,8})?$/.test(item.value)&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(item.observation_date);
     row.append(el('span',usable?' · '+item.value+' '+units[item.unit]+' · '+t('观测：','Observed: ')+item.observation_date:' · '+(statusNames[item.status]||statusNames.unavailable)));
     if(usable&&item.status==='stale')row.append(el('span',' · '+statusNames.stale));
     if(usable&&typeof item.release_date==='string'&&/^[0-9]{4}-[0-9]{2}-[0-9]{2}$/.test(item.release_date))row.append(el('span',' · '+t('发布批次日期：','Release date: ')+item.release_date));
     list.append(row);
    }
    result.replaceChildren(list);
    button.textContent=t('刷新宏观背景','Refresh context');
   }catch{
    if(node.isConnected)result.textContent=t('官方数据暂不可用，没有填入模拟数值。','Official data unavailable; no sample values were substituted.');
   }finally{active=false;button.disabled=false;}
  });
 }
 const body=document.querySelector('#body');
 if(!body)return;
 const draw=()=>body.querySelectorAll('[data-global-context]:not([data-global-mounted])').forEach(mount);
 new MutationObserver(draw).observe(body,{subtree:true,childList:true});draw();
})();

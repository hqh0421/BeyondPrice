(() => {
  'use strict';
  const endpoint = '/api/v1/live/settings';
  const providers = {
    hithink: [window.BPDisplay.copy('同花顺'), window.BPDisplay.copy('A 股行情与研究数据'), 'A', 'hithink_market'],
    okx_public: [window.BPDisplay.copy('OKX 公共行情'), window.BPDisplay.copy('加密货币 · BTC/USDT 现货 K 线'), 'K', 'okx_public']
  };
  const origins = {session:window.BPDisplay.copy('本次服务设置'), managed:window.BPDisplay.copy('部署端设置'), none:window.BPDisplay.copy('无启动配置')};
  let requested = null;
  document.addEventListener('click', e => {
    const key=e.target.closest('[data-pref-target]')?.dataset.prefTarget;
    if(Object.hasOwn(providers,key)) requested=key;
  }, true);
  const field=(name,text)=>'<label>'+text+'<input type="password" name="'+name+'" maxlength="2048" required autocomplete="new-password" spellcheck="false"></label>';
  function mount(root) {
    root.dataset.prefMounted='true';root.classList.add('bp-live-pref');
    let opened=null, busy=false, ready=false, info=null;
    const q=s=>root.querySelector(s);
    const row=(key)=>{
      const [name,desc,mark]=providers[key];
      const fields=key==='hithink'?field('key',window.BPDisplay.copy('行情 API Key')):window.BPDisplay.copy('<label class="bp-pref-check"><input name="enabled" type="checkbox">启用 BTC/USDT 公共行情</label>');
      const help=key==='hithink'?window.BPDisplay.copy('行情密钥不授予券商账户权限。'):window.BPDisplay.copy('无需账户或密钥。关闭后不再通过这一来源取行情。');
      return '<article class="bp-pref-source"><button type="button" class="bp-pref-row" data-pref-open="'+key+'" aria-expanded="false" aria-controls="pref-'+key+'"><span class="bp-pref-mark" aria-hidden="true">'+mark+'</span><span class="bp-pref-identity"><strong>'+name+'</strong><small>'+desc+'</small></span><span class="bp-pref-tag" data-pref-origin="'+key+window.BPDisplay.copy('">状态待查</span><span class="bp-pref-chevron" aria-hidden="true">›</span></button><form hidden id="pref-')+key+'" data-pref-form="'+key+'" autocomplete="off"><p class="bp-pref-help">'+help+'</p><div class="bp-pref-fields">'+fields+window.BPDisplay.copy('</div><div class="bp-pref-actions"><button type="submit">保存')+(key==='hithink'?window.BPDisplay.copy('行情密钥'):key==='okx_public'?window.BPDisplay.copy('行情开关'):window.BPDisplay.copy('只读配置'))+window.BPDisplay.copy('</button><button type="button" data-pref-close>取消</button><button type="button" class="bp-pref-reset" data-pref-reset="')+key+window.BPDisplay.copy('">恢复启动配置</button></div><p class="bp-pref-help" data-pref-scope="')+key+'"></p></form></article>';
    };
    root.innerHTML=window.BPDisplay.copy('<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>行情来源</h2><p>选择来源，查看配置或更新密钥。</p></div><button type="button" data-pref-refresh>刷新状态</button></div>')+row('hithink')+row('okx_public')+window.BPDisplay.copy('<details class="bp-pref-backup"><summary>备用来源与行情留存</summary><dl><div><dt>银河 · 盘中快照</dt><dd data-pref-galaxy>待查</dd></div><div><dt>BaoStock · 盘后日线</dt><dd data-pref-bao>待查</dd></div><div><dt>行情留存</dt><dd data-pref-capture>待查</dd></div></dl></details></section><div class="bp-pref-footer"><p>密钥不会回显或存入浏览器。此处更改在刷新后保留，重启服务后恢复部署端设置。</p><p data-pref-status role="status" aria-live="polite"></p></div>');
    const status=q('[data-pref-status]');
    function announce(msg,bad=false){status.textContent=msg;status.dataset.error=String(bad);}
    function controls(){
      root.setAttribute('aria-busy',String(busy));
      q('[data-pref-refresh]').disabled=busy;
      root.querySelectorAll('form input,form select,form button').forEach(el=>{
        el.disabled=busy||(!ready&&!el.hasAttribute('data-pref-close'))||(el.hasAttribute('data-pref-reset')&&el.dataset.active!=='true');
      });
      root.querySelectorAll('[data-pref-open]').forEach(el=>el.disabled=busy);
    }
    function show(key, focus=false) {
      for(const id of Object.keys(providers)){
        const form=q('[data-pref-form="'+id+'"]'),btn=q('[data-pref-open="'+id+'"]');
        const open=id===key;
        btn.setAttribute('aria-expanded',String(open));form.hidden=!open;
        if(!open) {form.reset();form.querySelectorAll('[type=password]').forEach(i=>i.value='');}
      }
      if(info)q('[name=enabled]').checked=info.okx_public;
      opened=key;
      if(focus&&key) q('[data-pref-open="'+key+'"]').focus({preventScroll:true});
    }
    function paint(d){
      if(d?.volatile!==true||!d.origins||!Object.values(providers).every(v=>typeof d[v[3]]==='boolean')||typeof d.market_capture!=='boolean')throw Error();
      info=d;ready=true;
      for(const [key,v] of Object.entries(providers)){
        const on=d[v[3]],origin=Object.hasOwn(origins,d.origins[key])?d.origins[key]:'none',tag=q('[data-pref-origin="'+key+'"]');
        tag.textContent=key==='okx_public'?(on?window.BPDisplay.copy('已启用'):window.BPDisplay.copy('未启用')):(on?window.BPDisplay.copy('已配置，未验证'):window.BPDisplay.copy('未配置'));tag.dataset.on=String(on);
        q('[data-pref-scope="'+key+'"]').textContent=window.BPDisplay.copy('配置来源：')+origins[origin]+window.BPDisplay.copy('。保存仅更新本地服务，不代表上游已连通。');
        q('[data-pref-reset="'+key+'"]').dataset.active=String(origin==='session');
      }
      q('[name=enabled]').checked=d.okx_public;
      q('[data-pref-galaxy]').textContent=d.galaxy_quote_standby_configured===true?window.BPDisplay.copy('已配置本机目录；须校验快照时间'):window.BPDisplay.copy('未启用');
      q('[data-pref-bao]').textContent=d.baostock_daily===true?window.BPDisplay.copy('已配置本机档案；须校验标的和日期'):window.BPDisplay.copy('未配置本机档案');
      q('[data-pref-capture]').textContent=d.market_capture?window.BPDisplay.copy('部署端已启用'):window.BPDisplay.copy('未启用');
    }
    async function update(payload){
      if(busy)return;busy=true;controls();announce(payload?window.BPDisplay.copy('正在保存…'):window.BPDisplay.copy('正在读取配置状态…'));
      const opts={credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store'};
      if(payload)Object.assign(opts,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      try{
        const r=await fetch(endpoint,opts);
        if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
        const d=await r.json();if(!root.isConnected)return;paint(d);
        if(payload){const key=opened;show(null);busy=false;controls();q('[data-pref-open="'+key+'"]')?.focus({preventScroll:true});announce(window.BPDisplay.copy('配置已更新。未向提供商验证连通性。'));document.dispatchEvent(new CustomEvent('bp:live-settings-changed'));}
        else announce(window.BPDisplay.copy('已读取本机配置状态。'));
      }catch(err){
        ready=false;info=null;
        root.querySelectorAll('[data-pref-origin]').forEach(el=>{el.textContent=window.BPDisplay.copy('状态待确认');delete el.dataset.on;});
        root.querySelectorAll('[data-pref-galaxy],[data-pref-bao],[data-pref-capture]').forEach(el=>el.textContent=window.BPDisplay.copy('待查'));
        announce(err.message==='403'?window.BPDisplay.copy('此环境未授权该操作；请刷新状态或联系部署管理员。'):err.message==='400'||err.message==='422'?window.BPDisplay.copy('配置未保存，请刷新状态后检查字段。'):window.BPDisplay.copy('无法确认配置状态，请检查本地服务后点「刷新状态」。'),true);
      }finally{busy=false;controls();}
    }
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');if(!b||b.disabled||busy)return;
      if(b.hasAttribute('data-pref-refresh'))void update();
      else if(b.dataset.prefOpen)show(opened===b.dataset.prefOpen?null:b.dataset.prefOpen);
      else if(b.hasAttribute('data-pref-close')){const last=opened;show(null);q('[data-pref-open="'+last+'"]').focus();}
      else if(b.dataset.prefReset&&ready){void update({action:'reset_'+b.dataset.prefReset});}
    });
    root.addEventListener('keydown',e=>{if(e.key==='Escape'&&opened&&!busy){e.preventDefault();const id=opened;show(null);q('[data-pref-open="'+id+'"]').focus();}});
    root.addEventListener('submit',e=>{
      const f=e.target.closest('[data-pref-form]');if(!f)return;e.preventDefault();if(!ready||busy||f.hidden)return;
      const passwords=[...f.querySelectorAll('input[type=password]')];
      const invalid=passwords.find(i=>!i.value.trim());if(invalid){invalid.focus();announce(window.BPDisplay.copy('请填写有效的密钥字段。'),true);return;}
      const v=new FormData(f),k=f.dataset.prefForm;
      const payload=k==='hithink'?{action:'set_hithink',key:v.get('key').trim()}:{action:'set_okx_public',enabled:v.has('enabled')};
      passwords.forEach(i=>i.value='');void update(payload);
    });
    show(requested,!!requested);requested=null;void update();
  }
  function mountDisplay(root){
    const d=window.BPDisplay,p=d.prefs;
    const names={'Asia/Shanghai':d.tr('北京时间','Beijing'),'Asia/Hong_Kong':d.tr('香港','Hong Kong'),'Asia/Singapore':d.tr('新加坡','Singapore'),'America/New_York':d.tr('纽约','New York'),'Europe/London':d.tr('伦敦','London'),UTC:'UTC',local:d.tr('跟随设备','Device time zone')};
    const priceControls='<fieldset class="bp-display-market"><legend>'+d.tr('行情图与指标','Charts and indicators')+'</legend><div class="bp-pref-fields"><label>'+d.tr('默认图型','Default chart')+'<select name="chart"><option value="candles">'+d.tr('K 线图','Candlesticks')+'</option><option value="line">'+d.tr('收盘折线','Closing-price line')+'</option></select></label></div><div class="bp-display-indicators">'+[['volume',d.tr('成交量','Volume')],['turnover',d.tr('成交额','Turnover')],['ma5',d.tr('5 期均线','MA5')],['ma20',d.tr('20 期均线','MA20')]].map(([key,label])=>'<label><input type="checkbox" name="'+key+'"> '+label+'</label>').join('')+'</div></fieldset>';
    root.innerHTML='<div class="bp-pref-heading"><div><h2>'+d.tr('显示偏好','Display preferences')+'</h2><p>'+d.tr('仅保存在此浏览器。时区只影响页面时间，不改变交易日、财报日期或原始数据。','Saved in this browser. Time zones change how timestamps are shown, not trading dates, filing dates or source data.')+'</p></div></div><form class="bp-display-form"><div class="bp-pref-fields"><label>'+d.tr('界面语言','Interface language')+'<select name="language"><option value="zh-CN">简体中文</option><option value="en-US">English</option></select></label><label>'+d.tr('显示时区','Display time zone')+'<select name="zone">'+d.zones.map(z=>'<option value="'+z+'">'+names[z]+'</option>').join('')+'</select></label><label>'+d.tr('时间格式','Clock format')+'<select name="clock"><option value="h23">'+d.tr('24 小时制','24-hour')+'</option><option value="h12">'+d.tr('12 小时制','12-hour')+'</option></select></label></div><p><span>'+d.tr('时间预览：','Preview: ')+'</span><output data-display-preview></output></p>'+priceControls+'<div class="bp-pref-actions"><button type="submit">'+d.tr('保存显示偏好','Save display preferences')+'</button><button type="button" data-display-reset>'+d.tr('恢复默认','Restore defaults')+'</button></div><p role="status" data-display-status></p></form>';
    const f=root.querySelector('form'), values=()=>({...Object.fromEntries(new FormData(f)),...Object.fromEntries(['volume','turnover','ma5','ma20'].map(key=>[key,f.elements.namedItem(key).checked]))});
    const preview=()=>{f.querySelector('output').textContent=d.preview(values());};
    function fill(prefs){for(const [k,v] of Object.entries(prefs)){const field=f.elements.namedItem(k);if(typeof v==='boolean')field.checked=v;else field.value=v;}preview();}
    fill(p);
    if(window.location.hash==='#display-preferences'){
      window.history.replaceState(null,'',window.location.pathname+window.location.search);
      f.querySelector('[data-display-status]').textContent=d.tr('显示偏好已保存。','Display preferences saved.');
      f.elements.namedItem('language').focus({preventScroll:true});
    }
    f.addEventListener('change',preview);
    f.querySelector('[data-display-reset]').addEventListener('click',()=>fill(d.defaults));
    f.addEventListener('submit',e=>{
      e.preventDefault();
      if(!d.save(values())){f.querySelector('[data-display-status]').textContent=d.tr('当前浏览器无法保存设置。','This browser could not save your preferences.');return;}
      window.location.hash='display-preferences';
      window.location.reload();
    });
  }
  const main=document.getElementById('body');if(!main)return;
  const find=()=>{main.querySelectorAll('[data-live-settings]:not([data-pref-mounted])').forEach(mount);main.querySelectorAll('[data-display-settings]:not([data-pref-mounted])').forEach(root=>{root.dataset.prefMounted='true';mountDisplay(root);});};
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();

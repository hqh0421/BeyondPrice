(() => {
  'use strict';
  const endpoint = '/api/v1/live/settings';
  const providers = {
    hithink: [window.BPDisplay.copy('同花顺'), window.BPDisplay.copy('A 股行情与研究数据'), 'A', 'hithink_market'],
    public_ashare: [window.BPDisplay.copy('A 股公开备源'), window.BPDisplay.tr('腾讯 → 新浪 → 东方财富（行情、公开财报与研究数据）','Tencent → Sina → Eastmoney (market data, filings and research)'), window.BPDisplay.tr('备','B'), 'public_ashare_standby'],
    okx_public: [window.BPDisplay.copy('OKX 公共行情'), window.BPDisplay.copy('加密货币 · BTC/USDT 现货 K 线'), 'K', 'okx_public']
  };
  const origins = {vault:window.BPDisplay.tr('已加密保存','Saved encrypted'),session:window.BPDisplay.copy('本次服务设置'), managed:window.BPDisplay.copy('部署端设置'), none:window.BPDisplay.copy('无启动配置')};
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
      const fields=key==='hithink'?field('key',window.BPDisplay.tr('行情接口密钥','Market data API key')):key==='public_ashare'?window.BPDisplay.copy('<label class="bp-pref-check"><input name="enabled" type="checkbox">启用 A 股公开备源链（腾讯 → 新浪 → 东财）</label>'):window.BPDisplay.copy('<label class="bp-pref-check"><input name="enabled" type="checkbox">启用 BTC/USDT 公共行情</label>');
      const help=key==='hithink'?window.BPDisplay.copy('行情密钥不授予券商账户权限。'):key==='public_ashare'?window.BPDisplay.copy('开启后可为行情、财报和公告提供备源，估值等研究工具与因子历史验证可直接查询公开来源。不读取账户。'):window.BPDisplay.copy('无需账户或密钥。关闭后不再通过这一来源取行情。');
      return '<article class="bp-pref-source"><button type="button" class="bp-pref-row" data-pref-open="'+key+'" aria-expanded="false" aria-controls="pref-'+key+'"><span class="bp-pref-mark" aria-hidden="true">'+mark+'</span><span class="bp-pref-identity"><strong>'+name+'</strong><small>'+desc+'</small></span><span class="bp-pref-tag" data-pref-origin="'+key+window.BPDisplay.copy('">状态待查</span><span class="bp-pref-chevron" aria-hidden="true">›</span></button><form hidden id="pref-')+key+'" data-pref-form="'+key+'" autocomplete="off"><p class="bp-pref-help">'+help+'</p><div class="bp-pref-fields">'+fields+window.BPDisplay.copy('</div><div class="bp-pref-actions"><button type="submit">保存')+(key==='hithink'?window.BPDisplay.copy('行情密钥'):key==='okx_public'||key==='public_ashare'?window.BPDisplay.copy('行情开关'):window.BPDisplay.copy('只读配置'))+window.BPDisplay.copy('</button><button type="button" data-pref-close>取消</button><button type="button" class="bp-pref-reset" data-pref-reset="')+key+window.BPDisplay.copy('">恢复启动配置</button></div><p class="bp-pref-help" data-pref-scope="')+key+'"></p></form></article>';
    };
    root.innerHTML=window.BPDisplay.copy('<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>行情来源</h2><p>选择来源，查看配置或更新密钥。</p></div><button type="button" data-pref-refresh>刷新状态</button></div>')+row('hithink')+row('public_ashare')+row('okx_public')+window.BPDisplay.copy('<details class="bp-pref-backup"><summary>备用来源与行情留存</summary><dl><div><dt>银河 · 盘中快照</dt><dd data-pref-galaxy>待查</dd></div><div><dt>BaoStock · 盘后日线</dt><dd data-pref-bao>待查</dd></div><div><dt>公开备源顺位</dt><dd data-pref-public-order>待查</dd></div><div><dt>行情留存</dt><dd data-pref-capture>待查</dd></div></dl></details></section><div class="bp-pref-footer"><p>密钥不会回显或存入浏览器。此处更改在刷新后保留，重启服务后恢复部署端设置。</p><p data-pref-status role="status" aria-live="polite"></p></div>');
    const status=q('[data-pref-status]'),tr=window.BPDisplay.tr;
    q('.bp-pref-footer p').textContent=tr('密钥不回显，空白表示未输入新值。临时设置重启后失效，届时优先恢复已加密保存的配置。','Keys are never shown. Blank means no new input. Temporary overrides expire on restart, restoring saved settings first.');
    const choice=document.createElement('select');
    choice.name='storage';choice.required=true;
    choice.setAttribute('aria-label',tr('密钥保管方式','Credential storage'));
    q('#pref-hithink .bp-pref-fields').append(choice);
    q('#pref-hithink [data-pref-reset]').textContent=tr('清除本地密钥并恢复默认配置','Delete local key and restore default settings');
    function announce(msg,bad=false){status.textContent=msg;status.dataset.error=String(bad);}
    function controls(){
      root.setAttribute('aria-busy',String(busy));
      q('[data-pref-refresh]').disabled=busy;
      root.querySelectorAll('form input,form select,form button').forEach(el=>{
        el.disabled=busy||(el.closest('#pref-public_ashare')&&info?.public_ashare_approved!==true&&!el.hasAttribute('data-pref-close'))||(!ready&&!el.hasAttribute('data-pref-close'))||(el.hasAttribute('data-pref-reset')&&el.dataset.active!=='true');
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
      if(info){
        q('#pref-okx_public [name=enabled]').checked=info.okx_public;
        q('#pref-public_ashare [name=enabled]').checked=info.public_ashare_standby;
      }
      opened=key;
      if(focus&&key) q('[data-pref-open="'+key+'"]').focus({preventScroll:true});
    }
    function paint(d){
      if(typeof d?.volatile!=='boolean'||!d.origins||!Object.values(providers).every(v=>typeof d[v[3]]==='boolean')||typeof d.market_capture!=='boolean')throw Error();
      info=d;ready=true;
      const available=d.vault_state==='ready';
      choice.replaceChildren(new Option(available?tr('加密保存到本机','Save encrypted locally'):d.vault_state==='locked'?tr('加密存储已锁定','Encrypted storage is locked'):tr('未启用加密保存','Encrypted storage unavailable'),available?'vault':'',true,true),new Option(tr('仅本次服务（重启失效）','Until restart'),'session'));
      for(const [key,v] of Object.entries(providers)){
        const on=d[v[3]],origin=Object.hasOwn(origins,d.origins[key])?d.origins[key]:'none',tag=q('[data-pref-origin="'+key+'"]');
        tag.textContent=(key==='okx_public'||key==='public_ashare')?(on?window.BPDisplay.copy('已启用'):window.BPDisplay.copy('未启用')):(on?window.BPDisplay.copy('已配置，未验证'):window.BPDisplay.copy('未配置'));tag.dataset.on=String(on);
        q('[data-pref-scope="'+key+'"]').textContent=window.BPDisplay.copy('配置来源：')+origins[origin]+window.BPDisplay.copy('。保存仅更新本地服务，不代表上游已连通。');
        q('[data-pref-reset="'+key+'"]').dataset.active=String(origin==='session'||origin==='vault');
      }
      q('#pref-okx_public [name=enabled]').checked=d.okx_public;
      q('#pref-public_ashare [name=enabled]').checked=d.public_ashare_standby;
      q('[data-pref-galaxy]').textContent=d.galaxy_quote_standby_configured===true?window.BPDisplay.copy('已配置，需核对行情时间'):window.BPDisplay.copy('未启用');
      q('[data-pref-bao]').textContent=d.baostock_daily===true?window.BPDisplay.copy('已配置，需核对标的与日期'):window.BPDisplay.copy('未配置本机档案');
      if(d.public_ashare_approved!==true)q('[data-pref-scope="public_ashare"]').textContent=tr('管理员尚未开放此来源。','This source is not enabled by your administrator.');
      const order=d.public_ashare_order?.a_daily;
      q('[data-pref-public-order]').textContent=Array.isArray(order)?order.map(v=>window.BPDisplay.copy(({'HiThink Financial-API':window.BPDisplay.tr('同花顺金融数据','HiThink Financial-API'),'Galaxy AmazingData':window.BPDisplay.tr('银河行情','Galaxy AmazingData'),'BaoStock':'BaoStock','Tencent Quote':'腾讯行情','Sina Finance':'新浪财经','Eastmoney':'东方财富'})[v]||window.BPDisplay.tr('未知','Unknown'))).join(' → '):window.BPDisplay.tr('腾讯 → 新浪 → 东方财富','Tencent → Sina → Eastmoney');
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
        root.querySelectorAll('[data-pref-galaxy],[data-pref-bao],[data-pref-public-order],[data-pref-capture]').forEach(el=>el.textContent=window.BPDisplay.copy('待查'));
        announce(err.message==='403'?window.BPDisplay.copy('此环境未授权该操作；请刷新状态或联系部署管理员。'):err.message==='400'||err.message==='422'?window.BPDisplay.copy('配置未保存，请刷新状态后检查字段。'):window.BPDisplay.copy('无法确认配置状态，请检查本地服务后点「刷新状态」。'),true);
      }finally{busy=false;controls();}
    }
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');if(!b||b.disabled||busy)return;
      if(b.hasAttribute('data-pref-refresh'))void update();
      else if(b.dataset.prefOpen)show(opened===b.dataset.prefOpen?null:b.dataset.prefOpen);
      else if(b.hasAttribute('data-pref-close')){const last=opened;show(null);q('[data-pref-open="'+last+'"]').focus();}
      else if(b.dataset.prefReset&&ready){if(b.dataset.prefReset==='hithink'&&!window.confirm(tr('删除本机保存和临时输入的行情密钥？部署提供的密钥不受影响。','Delete saved and temporary market keys? Deployment keys are unaffected.')))return;void update({action:'reset_'+b.dataset.prefReset});}
    });
    root.addEventListener('keydown',e=>{if(e.key==='Escape'&&opened&&!busy){e.preventDefault();const id=opened;show(null);q('[data-pref-open="'+id+'"]').focus();}});
    root.addEventListener('submit',e=>{
      const f=e.target.closest('[data-pref-form]');if(!f)return;e.preventDefault();if(!ready||busy||f.hidden)return;
      const passwords=[...f.querySelectorAll('input[type=password]')];
      const invalid=passwords.find(i=>!i.value.trim());if(invalid){invalid.focus();announce(window.BPDisplay.copy('请填写有效的密钥字段。'),true);return;}
      const v=new FormData(f),k=f.dataset.prefForm;
      const payload=k==='hithink'?{action:'set_hithink',storage:v.get('storage'),key:v.get('key').trim()}:k==='public_ashare'?{action:'set_public_ashare',enabled:v.has('enabled')}:{action:'set_okx_public',enabled:v.has('enabled')};
      passwords.forEach(i=>i.value='');void update(payload);
    });
    show(requested,!!requested);requested=null;void update();
  }
  function mountDisplay(root){
    const d=window.BPDisplay,p=d.prefs;
    const names={'Asia/Shanghai':d.tr('北京时间','Beijing'),'Asia/Hong_Kong':d.tr('香港','Hong Kong'),'Asia/Singapore':d.tr('新加坡','Singapore'),'America/New_York':d.tr('纽约','New York'),'Europe/London':d.tr('伦敦','London'),UTC:'UTC',local:d.tr('跟随设备','Device time zone')};
    const priceControls='<fieldset class="bp-display-market"><legend>'+d.tr('行情图与指标','Charts and indicators')+'</legend><div class="bp-pref-fields"><label>'+d.tr('默认图型','Default chart')+'<select name="chart"><option value="candles">'+d.tr('K 线图','Candlesticks')+'</option><option value="line">'+d.tr('收盘折线','Closing-price line')+'</option></select></label></div><div class="bp-display-indicators">'+[['volume',d.tr('成交量','Volume')],['turnover',d.tr('成交额','Turnover')],['ma5',d.tr('5 期均线','MA5')],['ma20',d.tr('20 期均线','MA20')]].map(([key,label])=>'<label><input type="checkbox" name="'+key+'"> '+label+'</label>').join('')+'</div></fieldset>';
    root.innerHTML='<div class="bp-pref-heading"><div><h2>'+d.tr('显示偏好','Display preferences')+'</h2><p>'+d.tr('保存于本机工作区。时区只影响页面时间，不改变交易日、财报日期或原始数据。','Saved to the local workspace. Time zones only change the displayed timestamps, not trading dates, filing dates or source data.')+'</p></div></div><form class="bp-display-form"><div class="bp-pref-fields"><label>'+d.tr('界面语言','Interface language')+'<select name="language"><option value="zh-CN">简体中文</option><option value="en-US">English</option></select></label><label>'+d.tr('显示时区','Display time zone')+'<select name="zone">'+d.zones.map(z=>'<option value="'+z+'">'+names[z]+'</option>').join('')+'</select></label><label>'+d.tr('时间格式','Clock format')+'<select name="clock"><option value="h23">'+d.tr('24 小时制','24-hour')+'</option><option value="h12">'+d.tr('12 小时制','12-hour')+'</option></select></label></div><p><span>'+d.tr('时间预览：','Preview: ')+'</span><output data-display-preview></output></p>'+priceControls+'<div class="bp-pref-actions"><button type="submit">'+d.tr('保存显示偏好','Save display preferences')+'</button><button type="button" data-display-reset>'+d.tr('恢复默认','Restore defaults')+'</button></div><p role="status" data-display-status></p></form>';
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
    f.addEventListener('submit',async e=>{
      e.preventDefault();
      if(!d.save(values())){f.querySelector('[data-display-status]').textContent=d.tr('当前浏览器无法保存设置。','This browser could not save your preferences.');return;}
      await window.BPWorkspace.pump();
      window.location.hash='display-preferences';
      window.location.reload();
    });
  }
  function mountWorkspace(restoreBox){
    const d=window.BPDisplay;
    restoreBox.innerHTML='<div class="bp-pref-heading"><div><h2>'+d.tr('本机工作区备份','Local workspace backup')+'</h2><p>'+d.tr('仅包含自选、自己的笔记和显示偏好。备份是明文文件，不包含密钥或账户资产。','Only watchlist, notes and display preferences. The JSON is readable and excludes keys and balances.')+'</p></div></div>'+
      '<div class="bp-pref-actions"><button type="button" data-workspace-export>'+d.tr('导出备份','Export backup')+'</button><button type="button" data-workspace-import>'+d.tr('选择备份…','Choose backup…')+'</button><input type="file" accept=".json,application/json" hidden data-workspace-file><button type="button" data-workspace-retry>'+d.tr('重试保存','Retry sync')+'</button></div>'+
      '<div data-workspace-review hidden><p>'+d.tr('恢复会替换本机的自选、笔记和偏好。建议先导出当前备份。','Restore replaces the local watchlist, notes and preferences. Export the current copy first.')+'</p><div class="bp-pref-actions"><button type="button" data-workspace-confirm>'+d.tr('确认恢复','Restore')+'</button><button type="button" data-workspace-cancel>'+d.tr('取消','Cancel')+'</button></div></div><p class="sub" role="status" data-workspace-message></p>';
    const w=window.BPWorkspace, wq=s=>restoreBox.querySelector(s);
    const file=wq('[data-workspace-file]'), review=wq('[data-workspace-review]'), msg=wq('[data-workspace-message]'), confirm=wq('[data-workspace-confirm]');
    let restorePlan=null;
    wq('[data-workspace-export]').onclick=()=>{
     const url=URL.createObjectURL(new Blob([JSON.stringify(w.exportData(),null,2)],{type:'application/json'}));
     const a=document.createElement('a');a.href=url;a.download='beyondprice-workspace-'+new Date().toISOString().slice(0,10)+'.json';a.click();
     setTimeout(()=>URL.revokeObjectURL(url),5000);
    };
    wq('[data-workspace-retry]').onclick=async()=>{
     await w.pump(true);
     msg.textContent=w.status()==='saved'?d.tr('已保存至本机。','Saved locally.'):w.status()==='conflict'?
      d.tr('另一窗口已修改。当前未同步的内容仍留在浏览器里，可先导出备份。','Another window changed the workspace. Your browser copy remains available to export.'):
      d.tr('仍无法保存到本机。','Could not save locally.');
    };
    wq('[data-workspace-import]').onclick=()=>file.click();
    wq('[data-workspace-cancel]').onclick=()=>{restorePlan=null;review.hidden=true;msg.textContent='';};
    file.onchange=async()=>{
     const item=file.files[0];file.value='';if(!item)return;
     restorePlan=null;review.hidden=true;
     try{
      if(item.size>2*1024*1024)throw Error('size');
      const raw=JSON.parse(await item.text());
      restorePlan=await w.prepareRestore(raw);review.hidden=false;confirm.focus();msg.textContent='';
     }catch{msg.textContent=d.tr('备份无法读取，或本机服务未连接。当前工作区未变更。','The backup could not be read or the local service is offline. Nothing changed.');}
    };
    confirm.onclick=async()=>{
     if(!restorePlan)return;
     confirm.disabled=true;
     try{await w.restore(restorePlan);location.hash='display-preferences';location.reload();}
     catch(e){
      msg.textContent=e.status===409?d.tr('其他窗口已修改，请重新选择备份核对。','Another window changed the workspace. Select the backup again to review.'):
       d.tr('恢复失败，未确认保存，请重新核对工作区或备份格式。','Restore could not be confirmed. Check your workspace and backup format.');
      restorePlan=null;review.hidden=true;
     }finally{confirm.disabled=false;}
    };
  }
  const main=document.getElementById('body');if(!main)return;
  const mountOnce=(attribute,render)=>main.querySelectorAll('['+attribute+']:not([data-pref-mounted])').forEach(root=>{root.dataset.prefMounted='true';render(root);});
  const find=()=>{mountOnce('data-live-settings',mount);mountOnce('data-display-settings',mountDisplay);mountOnce('data-workspace-settings',mountWorkspace);};
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();

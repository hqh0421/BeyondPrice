(() => {
  'use strict';
  const endpoint = '/api/v1/live/settings';
  const providers = {
    hithink: ['同花顺', 'A 股行情与研究数据', 'A', 'hithink_market'],
    okx_public: ['OKX 公共行情', '加密货币 · BTC/USDT 现货 K 线', 'K', 'okx_public'],
    okx_read: ['OKX 只读账户', '账户授权 · BTC 与 USDT 余额', '◎', 'okx_read_account']
  };
  const origins = {session:'本次服务设置', managed:'部署端设置', none:'无启动配置'};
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
      const fields=key==='hithink'?field('key','行情 API Key'):key==='okx_public'?'<label class="bp-pref-check"><input name="enabled" type="checkbox">启用 BTC/USDT 公共行情</label>':
        '<label>账户注册站点<select name="region"><option value="global">全球站</option><option value="us-au">美国 / 澳大利亚站</option><option value="eea">欧洲经济区站</option></select></label>'+field('api_key','API Key')+field('api_secret','Secret Key')+field('passphrase','Passphrase');
      const help=key==='hithink'?'行情密钥不授予券商账户权限。':key==='okx_public'?'无需账户或密钥。关闭后不再通过这一来源取行情。':'仅使用 Read 权限。请勿提供交易或提现密钥；保存不会读取余额。';
      return '<article class="bp-pref-source"><button type="button" class="bp-pref-row" data-pref-open="'+key+'" aria-expanded="false" aria-controls="pref-'+key+'"><span class="bp-pref-mark" aria-hidden="true">'+mark+'</span><span class="bp-pref-identity"><strong>'+name+'</strong><small>'+desc+'</small></span><span class="bp-pref-tag" data-pref-origin="'+key+'">状态待查</span><span class="bp-pref-chevron" aria-hidden="true">›</span></button><form hidden id="pref-'+key+'" data-pref-form="'+key+'" autocomplete="off"><p class="bp-pref-help">'+help+'</p><div class="bp-pref-fields">'+fields+'</div><div class="bp-pref-actions"><button type="submit">保存'+(key==='hithink'?'行情密钥':key==='okx_public'?'行情开关':'只读配置')+'</button><button type="button" data-pref-close>取消</button><button type="button" class="bp-pref-reset" data-pref-reset="'+key+'">恢复启动配置</button></div><p class="bp-pref-help" data-pref-scope="'+key+'"></p></form></article>';
    };
    root.innerHTML='<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>行情来源</h2><p>选择来源，查看配置或更新密钥。</p></div><button type="button" data-pref-refresh>刷新状态</button></div>'+row('hithink')+row('okx_public')+'<details class="bp-pref-backup"><summary>备用来源与行情留存</summary><dl><div><dt>银河 · 盘中快照</dt><dd data-pref-galaxy>待查</dd></div><div><dt>BaoStock · 盘后日线</dt><dd data-pref-bao>待查</dd></div><div><dt>行情留存</dt><dd data-pref-capture>待查</dd></div></dl></details></section><section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>账户授权</h2><p>独立于行情。只有你主动读取时才查询余额。</p></div><button type="button" data-page="connections" data-account-target="okx">查看账户连接 ›</button></div>'+row('okx_read')+'</section><div class="bp-pref-footer"><p>密钥不会回显或存入浏览器。此处更改在刷新后保留，重启服务后恢复部署端设置。</p><p data-pref-status role="status" aria-live="polite"></p></div>';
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
        tag.textContent=key==='okx_public'?(on?'已启用':'未启用'):(on?'已配置，未验证':'未配置');tag.dataset.on=String(on);
        q('[data-pref-scope="'+key+'"]').textContent='配置来源：'+origins[origin]+'。保存仅更新本地服务，不代表上游已连通。';
        q('[data-pref-reset="'+key+'"]').dataset.active=String(origin==='session');
      }
      q('[name=enabled]').checked=d.okx_public;
      q('[data-pref-galaxy]').textContent=d.galaxy_quote_standby_configured===true?'已配置本机目录；须校验快照时间':'未启用';
      q('[data-pref-bao]').textContent=d.baostock_daily===true?'已配置本机档案；须校验标的和日期':'未配置本机档案';
      q('[data-pref-capture]').textContent=d.market_capture?'部署端已启用':'未启用';
    }
    async function update(payload){
      if(busy)return;busy=true;controls();announce(payload?'正在保存…':'正在读取配置状态…');
      const opts={credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store'};
      if(payload)Object.assign(opts,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      try{
        const r=await fetch(endpoint,opts);
        if(!r.ok){await r.body?.cancel().catch(()=>{});throw Error(String(r.status));}
        const d=await r.json();if(!root.isConnected)return;paint(d);
        if(payload){const key=opened;show(null);busy=false;controls();q('[data-pref-open="'+key+'"]')?.focus({preventScroll:true});announce('配置已更新。未向提供商验证连通性。');document.dispatchEvent(new CustomEvent('bp:live-settings-changed'));}
        else announce('已读取本机配置状态。');
      }catch(err){
        ready=false;info=null;
        root.querySelectorAll('[data-pref-origin]').forEach(el=>{el.textContent='状态待确认';delete el.dataset.on;});
        root.querySelectorAll('[data-pref-galaxy],[data-pref-bao],[data-pref-capture]').forEach(el=>el.textContent='待查');
        announce(err.message==='403'?'此环境未授权该操作；请刷新状态或联系部署管理员。':err.message==='400'||err.message==='422'?'配置未保存，请刷新状态后检查字段。':'无法确认配置状态，请检查本地服务后点「刷新状态」。',true);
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
      const invalid=passwords.find(i=>!i.value.trim());if(invalid){invalid.focus();announce('请填写有效的密钥字段。',true);return;}
      const v=new FormData(f),k=f.dataset.prefForm;
      const payload=k==='hithink'?{action:'set_hithink',key:v.get('key').trim()}:k==='okx_public'?{action:'set_okx_public',enabled:v.has('enabled')}:{action:'set_okx_read',region:v.get('region'),api_key:v.get('api_key').trim(),api_secret:v.get('api_secret'),passphrase:v.get('passphrase'),simulated:false};
      passwords.forEach(i=>i.value='');void update(payload);
    });
    show(requested,!!requested);requested=null;void update();
  }
  const main=document.getElementById('body');if(!main)return;
  const find=()=>main.querySelectorAll('[data-live-settings]:not([data-pref-mounted])').forEach(mount);
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();

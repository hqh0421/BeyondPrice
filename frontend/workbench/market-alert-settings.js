(() => {
  'use strict';
  const main=document.getElementById('body');if(!main)return;
  const d=window.BPDisplay,tr=d.tr;
  const names={dingtalk:tr('钉钉','DingTalk'),feishu:tr('飞书','Feishu'),wecom:tr('企业微信','WeCom')};
  const labels={off:tr('已停止','Off'),waiting:tr('等待新的报价','Waiting for new quote'),not_fresh:tr('报价过期或来源未核实','Quote is stale or its source is unverified'),
    quiet:tr('安静时段，未发送','Quiet hours; not sent'),below_condition:tr('未达到阈值','Condition not met'),
    cooldown:tr('冷却中，未发送','Cooling down; not sent'),queued:tr('已进入发送队列，请查阅发送记录','Queued; see delivery history'),
    queue_full:tr('队列已满，未发送','Queue full; not sent'),channel_changed:tr('渠道已变更，需重新授权','Channel changed; reauthorize'),
    watch_removed:tr('标的已移出自选，已停止','Removed from watchlist; off')};
  const errors={MARKET_ALERT_NOT_WATCHED:tr('请先把标的加入自选并保存。','Add and save the instrument in your watchlist first.'),
    MARKET_ALERT_CHANGED:tr('规则已变更，请刷新。','Rule changed; refresh.'),
    MARKET_ALERT_CHANNEL_UNTESTED:tr('所有选中的机器人须先通过通道测试。','Test all selected bots first.'),
    MARKET_ALERT_CONSENT_REQUIRED:tr('发送提醒尚未启用，或订阅未确认。','Alert delivery is not enabled or the subscription is unconfirmed.'),
    MARKET_ALERT_VAULT_LOCKED:tr('加密库未就绪。','Encrypted vault unavailable.'),
    MARKET_ALERT_LIMIT:tr('最多 40 条规则。','Up to 40 rules.'),
    MARKET_ALERT_INVALID:tr('参数无效，请核对阈值、时间和渠道。','Check threshold, quiet hours and channels.')};
  const text=(tag,value,cls)=>{const e=document.createElement(tag);e.textContent=value;if(cls)e.className=cls;return e;};
  const refreshers=new WeakMap();
  function mount(root) {
    root.dataset.marketAlertMounted='true';root.classList.add('bp-live-pref');
    root.innerHTML='<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+tr('自选行情提醒','Watchlist alerts')+
      '</h2><p>'+tr('仅检查本机已查看且获授权的最新报价，不额外请求行情。每条规则需单独授权。','Alerts use only the latest authorized quotes viewed here. They do not fetch new quotes. Approve each rule separately.')+
      '</p></div><button type="button" data-market-refresh>'+tr('刷新','Refresh')+'</button></div>'+
      '<div class="bp-market-alert-guide"><div><p data-market-policy></p><p>'+tr('请先在消息提醒中配置并测试群机器人；发送回执也在该标签查看。','Configure and test group bots in Notifications, where delivery receipts are also listed.')+
      '</p></div><button type="button" data-settings-tab="notifications">'+tr('打开消息提醒','Open Notifications')+'</button></div>'+
      '<details class="bp-market-alert-editor"><summary>'+tr('新增阈值规则','Add threshold rule')+'</summary>'+
      '<form autocomplete="off"><div class="bp-pref-fields"><label>'+tr('自选标的','Watchlist symbol')+'<select name="symbol" required></select></label>'+
      '<label>'+tr('指标','Metric')+'<select name="metric"><option value="price">'+tr('最新价','Last price')+'</option><option value="change_24h_pct">'+tr('24小时涨跌幅 (%)','24h change (%)')+'</option></select></label>'+
      '<label>'+tr('条件','Condition')+'<select name="operator"><option value="gte">≥</option><option value="lte">≤</option></select></label>'+
      '<label>'+tr('阈值','Threshold')+'<input name="threshold" inputmode="decimal" type="text" maxlength="20" required></label>'+
      '<label>'+tr('冷却（分钟）','Cooldown (minutes)')+'<input name="cooldown_minutes" type="number" min="1" max="1440" value="30" required></label>'+
      '<label>'+tr('安静时段开始（北京时间）','Quiet start (UTC+8)')+'<input name="quiet_start" type="time"></label>'+
      '<label>'+tr('安静时段结束（北京时间）','Quiet end (UTC+8)')+'<input name="quiet_end" type="time"></label></div>'+
      '<p>'+tr('两个时间均留空表示无安静时段；允许跨午夜。A股只支持带有效标的时间的价格，BTC 使用 OKX 现货滚动 24 小时口径。','Leave both times blank for no quiet window; overnight ranges are supported. A-shares require a valid symbol timestamp; BTC uses OKX spot rolling 24-hour data.')+'</p>'+
      '<fieldset><legend>'+tr('群机器人','Group bots')+'</legend><div data-market-channels class="bp-market-alert-channels"></div></fieldset>'+
      '<div class="bp-pref-actions"><button type="submit">'+tr('保存为关闭状态','Save disabled')+'</button><button type="button" data-market-cancel>'+tr('取消','Cancel')+'</button></div>'+
      '</form></details><div class="bp-market-alert-list" data-market-rules></div><div class="bp-pref-footer"><p role="status" data-market-status></p></div></section>';
    const q=s=>root.querySelector(s),form=q('form'),details=q('details'),summary=q('summary'),channelList=q('[data-market-channels]'),list=q('[data-market-rules]');
    let snapshot=null,busy=false,edit=null,fingerprint="",readError=false;
    const slot=k=>form.elements.namedItem(k);
    const announce=(msg,bad=false)=>{q('[data-market-status]').textContent=msg;q('[data-market-status]').dataset.error=String(bad);};
    const restrictMetric=()=>{
      const btc=slot('symbol').value==='BTC-USDT';slot('metric').querySelector('[value=change_24h_pct]').disabled=!btc;
      if(!btc&&slot('metric').value==='change_24h_pct')slot('metric').value='price';
    };
    function choices(preserve=true) {
      const symbol=slot('symbol').value,checked=preserve?new Set([...channelList.querySelectorAll('input:checked')].map(x=>x.value)):new Set();
      slot('symbol').replaceChildren();
      for(const key of snapshot?.watchlist||[]){const option=text('option',key);option.value=key;slot('symbol').append(option);}
      if(preserve&&[...slot('symbol').options].some(o=>o.value===symbol))slot('symbol').value=symbol;
      channelList.replaceChildren();
      for(const [key,label] of Object.entries(names)){
        const item=document.createElement('label'),input=document.createElement('input');
        input.type='checkbox';input.name='channels';input.value=key;input.checked=checked.has(key);
        item.append(input,document.createTextNode(label+(snapshot?.available_channels.includes(key)?'':tr('（待测试）',' (untested)'))));
        channelList.append(item);
      }
      restrictMetric();
    }
    function controls(){
      q('[data-market-refresh]').disabled=busy;
      for(const el of form.querySelectorAll('input,select,button'))el.disabled=busy||!snapshot||!snapshot.watchlist.length;
      restrictMetric();
      for(const btn of list.querySelectorAll('button')){
        const rule=snapshot?.rules.find(r=>r.id===btn.dataset.id);
        btn.disabled=busy||!rule||(btn.dataset.action==='enable'&&(!snapshot.delivery_allowed||snapshot.vault_state!=='ready'||!rule.in_watchlist||!rule.channels.every(c=>snapshot.available_channels.includes(c))));
      }
    }
    function render(data) {
      snapshot=data;
      q('[data-market-policy]').textContent=(!data.delivery_allowed?tr('提醒发送未启用，仍可保存规则。','Alert delivery is off. Rules can still be saved.'):tr('提醒发送已启用，请按需订阅规则。','Alert delivery is enabled. Subscribe to individual rules.'))+
        (data.vault_state!=='ready'?' '+tr('本机凭据库未就绪，不能启用订阅。','Vault unavailable; subscriptions cannot be enabled.'):'')+
        (!data.watchlist.length?' '+tr('请先添加自选。','Add watchlist symbols first.'):'');
      choices(true);list.replaceChildren();
      if(!data.rules.length)list.append(text('p',tr('暂无阈值提醒规则。','No threshold rules yet.')));
      for(const rule of data.rules){
        const card=document.createElement('article');card.className='bp-market-alert-rule';
        const head=document.createElement('header'),title=text('strong',rule.symbol+' · '+(rule.metric==='price'?tr('价格','Price'):tr('24h 涨跌幅','24h change'))+' '+(rule.operator==='gte'?'≥':'≤')+' '+rule.threshold+(rule.metric==='price'?'':'%'));
        const badge=text('span',rule.enabled&&rule.in_watchlist?(data.delivery_allowed&&data.vault_state==='ready'?tr('已订阅','Subscribed'):tr('订阅保留，当前不能外发','Subscribed; unavailable')):rule.enabled?tr('已移出自选，不触发','Not watched; no alerts'):tr('关闭','Off'),'bp-pref-tag');
        badge.dataset.on=String(rule.enabled&&rule.in_watchlist&&data.delivery_allowed&&data.vault_state==='ready');head.append(title,badge);card.append(head);
        card.append(text('p',rule.channels.map(c=>names[c]).join(' / ')+' · '+tr('冷却','Cooldown')+' '+rule.cooldown_minutes+' '+tr('分钟','min')+(rule.quiet_start?' · UTC+8 '+rule.quiet_start+'–'+rule.quiet_end:'')));
        card.append(text('p',(labels[rule.last_result]||tr('状态待确认','Unknown'))+(rule.last_checked_at?' · '+d.time(rule.last_checked_at):'')));
        const actions=document.createElement('div');actions.className='bp-pref-actions';
        for(const [action,label] of [[rule.enabled?'disable':'enable',rule.enabled?tr('停止','Stop'):tr('启用订阅','Subscribe')],['edit',tr('编辑','Edit')],['delete',tr('删除','Delete')]]){
          const button=text('button',label);button.type='button';button.dataset.action=action;button.dataset.id=rule.id;actions.append(button);
        }
        card.append(actions);list.append(card);
      }
    }
    async function update(payload) {
      if(busy||!root.isConnected)return;busy=true;controls();
      try{
        const headers={'X-BP-Local':'1'},opts={headers,credentials:'same-origin',mode:'same-origin',redirect:'error',cache:'no-store',signal:AbortSignal.timeout(payload?25000:10000)};
        if(payload){headers['Content-Type']='application/json';Object.assign(opts,{method:'POST',body:JSON.stringify(payload)});}
        const r=await fetch('/api/v1/market-alerts',opts),data=await r.json();if(!r.ok)throw Error(data.code||'HTTP');
        if(!root.isConnected)return;const key=JSON.stringify(data);if(!snapshot||key!==fingerprint||payload){render(data);fingerprint=key;}
        if(readError){announce('');readError=false;}
        if(payload){if(payload.action==='save'){reset();details.open=false;summary.focus({preventScroll:true});}
          announce(tr('本地规则已更新。','Local rule updated.'));document.dispatchEvent(new Event('bp:market-alerts-changed'));}
      }catch(err){if(root.isConnected){snapshot=null;readError=!payload;announce(errors[err.message]||tr('状态待确认，请刷新。','Status unconfirmed; refresh.'),true);}}
      finally{busy=false;if(root.isConnected)controls();}
    }
    function reset(){edit=null;form.reset();choices(false);summary.textContent=tr('新增阈值规则','Add threshold rule');}
    form.addEventListener('submit',e=>{
      e.preventDefault();if(!snapshot||busy)return;
      const values=new FormData(form),channels=values.getAll('channels');if(!channels.length){announce(tr('至少选择一个渠道。','Select at least one bot.'),true);return;}
      void update({action:'save',id:edit?.id||crypto.randomUUID().replaceAll('-',''),version:edit?.version||null,
        symbol:values.get('symbol'),metric:values.get('metric'),operator:values.get('operator'),threshold:String(values.get('threshold')).trim(),
        cooldown_minutes:Number(values.get('cooldown_minutes')),quiet_start:values.get('quiet_start')||null,quiet_end:values.get('quiet_end')||null,channels});
    });
    slot('symbol').addEventListener('change',restrictMetric);
    root.addEventListener('click',e=>{
      const button=e.target.closest('button');if(!button||button.disabled||busy)return;
      if(button.hasAttribute('data-market-refresh')){void update();return;}
      if(button.hasAttribute('data-market-cancel')){reset();details.open=false;summary.focus();return;}
      const rule=snapshot?.rules.find(r=>r.id===button.dataset.id),action=button.dataset.action;if(!rule||!action)return;
      if(action==='edit'){
        edit=rule;details.open=true;summary.textContent=tr('编辑阈值（保存后停止订阅）','Edit threshold (saving turns it off)');
        for(const k of ['symbol','metric','operator','threshold','cooldown_minutes','quiet_start','quiet_end'])slot(k).value=rule[k]??'';
        for(const input of channelList.querySelectorAll('input'))input.checked=rule.channels.includes(input.value);
        restrictMetric();slot('symbol').focus();return;
      }
      const payload={action,id:rule.id,version:rule.version};
      if(action==='enable'){
        if(!window.confirm(tr('允许这条规则达到阈值时，向选中的机器人发送固定提醒（不含标的、价格或账户数据）？','Allow this rule to send a fixed alert to selected bots when met (no symbol, quote or account data)?')))return;
        payload.consent=true;
      }else if(action==='delete'&&!window.confirm(tr('删除此规则并取消排队提醒？','Delete this rule and cancel queued alerts?')))return;
      void update(payload);
    });
    refreshers.set(root,()=>{if(root.isConnected&&!busy)void update();});
    window.BPLocalRead(root,()=>details.open?undefined:update());
  }
  const find=()=>main.querySelectorAll('[data-market-alert-settings]:not([data-market-alert-mounted])').forEach(mount);
  document.addEventListener('bp:im-configuration-changed',()=>main.querySelectorAll('[data-market-alert-settings]').forEach(root=>refreshers.get(root)?.()));
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();

(() => {
  'use strict';
  const main = document.getElementById('body');
  if (!main) return;
  const d = window.BPDisplay, tr = d.tr;
  const names = {dingtalk: tr('钉钉','DingTalk'), feishu: tr('飞书','Feishu'), wecom: tr('企业微信','WeCom')};
  const hints = {dingtalk:'oapi.dingtalk.com/robot/send',feishu:'open.feishu.cn/open-apis/bot/v2/hook',wecom:'qyapi.weixin.qq.com/cgi-bin/webhook/send'};
  const states = {
    queued:tr('排队','Queued'),sending:tr('发送中','Sending'),accepted:tr('平台已确认接收','Provider accepted'),
    rejected:tr('平台拒绝','Rejected'),blocked:tr('安全门禁阻止','Blocked'),uncertain:tr('结果不确定，不自动重发','Uncertain; no automatic retry'),
    expired:tr('已过期','Expired'),canceled:tr('已取消','Canceled'),queue_full:tr('队列已满，未发送','Queue full; not sent')
  };
  const events = {market_threshold:tr('行情阈值','Market threshold'),test:tr('通道测试','Channel test'),research_completed:tr('投研完成','Research completed')};
  const errors = {
    IM_VAULT_LOCKED:tr('本机加密库未解锁，不能保存或发送。','Unlock the local vault before saving or sending.'),
    IM_DELIVERY_DISABLED:tr('部署端尚未授权外发。','Outbound delivery is disabled by deployment policy.'),
    IM_CONFIGURATION_CHANGED:tr('配置已变更，请刷新后再试。','Configuration changed. Refresh and try again.'),
    IM_TEST_REQUIRED:tr('请先完成当前配置的通道测试。','Test the current configuration first.'),
    IM_TEST_RATE_LIMIT:tr('同一通道 30 秒内只能提交一次测试。','Only one test per channel every 30 seconds.'),
    IM_QUEUE_FULL:tr('消息队列已满，未发送。','Queue full. Nothing was sent.'),
    IM_INVALID:tr('地址、签名或请求格式不符，请核对。','Invalid endpoint, signature or request format.')
  };
  const refreshers=new WeakMap();
  function mount(root) {
    root.dataset.imMounted = 'true';
    root.classList.add('bp-live-pref');
    const icon={dingtalk:tr('钉','D'),feishu:tr('飞','F'),wecom:tr('企','W')};
    const cards = Object.keys(names).map(key => '<article class="bp-im-card" data-im-channel="'+key+'"><header><h3><span class="bp-im-mark" aria-hidden="true">'+icon[key]+'</span>'+names[key]+'</h3><span class="bp-pref-tag" data-im-state></span></header>'+
      '<p>'+hints[key]+'</p><details><summary>'+tr('配置或更换机器人','Configure or replace bot')+'</summary>'+
      '<form autocomplete="off"><div class="bp-pref-fields"><label>'+tr('Webhook 地址','Webhook URL')+
      '<input type="password" name="url" required maxlength="512" autocomplete="new-password" spellcheck="false"></label>'+
      (key==='wecom'?'':'<label>'+tr('签名密钥（可选）','Signature secret (optional)')+
      '<input type="password" name="secret" maxlength="256" autocomplete="new-password" spellcheck="false"></label>')+
      '</div><button type="submit">'+tr('加密保存（默认关闭）','Save encrypted (disabled)')+'</button></form></details>'+
      '<div class="bp-pref-actions" data-im-actions><button type="button" data-action="test" disabled>'+tr('测试通道','Test')+'</button>'+
      '<button type="button" data-action="enable" hidden>'+tr('订阅投研完成','Subscribe to research completion')+'</button>'+
      '<button type="button" data-action="disable" hidden>'+tr('停止提醒','Stop')+'</button>'+
      '<button type="button" data-action="delete" hidden>'+tr('删除配置','Delete')+'</button></div><p class="bp-im-test-hint" data-im-test-hint></p></article>').join('');
    root.innerHTML='<section class="bp-pref-panel"><div class="bp-pref-heading"><div><h2>'+tr('消息提醒','Notifications')+
      '</h2><p>'+tr('三种群机器人可分别订阅。投研完成只发送固定提示，不发送报告、问题、账户或资产。自选阈值规则在行情提醒标签配置。','Subscribe channels separately. Completion alerts contain no report, question, account or holdings. Configure watchlist threshold rules in Market alerts.')+
      '</p></div><button type="button" data-im-refresh>'+tr('刷新','Refresh')+'</button></div>'+
      '<p class="bp-im-policy" data-im-policy></p><div class="bp-im-grid">'+cards+'</div></section>'+
      '<section class="bp-pref-panel bp-im-history"><div class="bp-pref-heading"><h2>'+tr('最近发送状态','Recent delivery status')+'</h2></div>'+
      '<p data-im-history-note class="bp-im-history-note" hidden>'+tr('以下为上次确认的记录，请刷新状态。','Last confirmed records. Refresh to check the current state.')+'</p><div data-im-history class="bp-im-list"></div></section>'+
      '<div class="bp-pref-footer"><p>'+tr('平台接收不等同于群内已读。停止或删除仅取消未发送消息，已提交的请求无法撤回。历史最多保留 2,000 条。','Provider acceptance is not a read receipt. Stop or delete cancels unsent records only. History retains up to 2,000 records.')+
      '</p><p role="status" data-im-status></p></div>';
    let snapshot=null,busy=false,fingerprint="",readError=false,loop;
    const q = s=>root.querySelector(s), status=q('[data-im-status]');
    const channelState = key=>snapshot?.channels.find(v=>v.channel===key);
    const announce=(text,bad=false)=>{status.textContent=text;status.dataset.error=String(bad);};
    function controls() {
      q('[data-im-refresh]').disabled=busy;
      root.querySelectorAll('[data-im-channel]').forEach(card=>{
        const s=channelState(card.dataset.imChannel), ready=!!s, vault=snapshot?.vault_state==='ready', allowed=snapshot?.delivery_allowed===true;
        const configured=!!s?.configured, summary=card.querySelector('summary');
        summary.textContent=!ready?tr('配置或更换机器人','Configure or replace bot'):
          configured?tr('更换机器人配置','Replace bot configuration'):tr('配置机器人','Configure bot');
        if(!ready) {
          const label=card.querySelector('[data-im-state]');
          label.textContent=tr('状态待确认','Status unconfirmed');
          label.dataset.on='false';
        }
        card.querySelectorAll('form input,form button').forEach(el=>el.disabled=busy||!ready||!vault);
        const visible = {
          test:true,
          enable:configured&&vault&&allowed&&s.tested&&!s.enabled,
          disable:configured&&(s.enabled||s.market_subscribed),
          delete:configured
        };
        const actions=card.querySelector('[data-im-actions]');
        actions.hidden=!Object.values(visible).some(Boolean);
        for (const btn of actions.querySelectorAll('[data-action]')) {
          btn.hidden=!visible[btn.dataset.action];
          btn.disabled=busy||btn.hidden||(btn.dataset.action==='test'&&!(configured&&vault&&(snapshot?.test_allowed??allowed)));
          if(btn.dataset.action==='test'){
            btn.title=!ready?tr('状态未确认','Status unconfirmed'):!configured?tr('请先保存机器人配置','Configure the bot first'):!vault?tr('本地密钥库不可用','Local vault unavailable'):!(snapshot?.test_allowed??allowed)?tr('部署策略未允许测试','Testing disabled by deployment policy'):'';
            card.querySelector('[data-im-test-hint]').textContent=btn.title;
          }
        }
      });
    }
    function paint(data) {
      snapshot=data;
      q('[data-im-policy]').textContent=(data.vault_state==='ready'?tr('本地加密密钥库已就绪。','Local encrypted vault ready.'):tr('本地密钥库不可用。','Local vault unavailable.'))+' '+
        ((data.test_allowed??data.delivery_allowed)?tr('允许手动发送测试。','Explicit test delivery allowed.'):tr('部署策略关闭测试外发。','Test delivery disabled by deployment policy.'))+' '+
        (data.delivery_allowed?tr('订阅外发可用，需明确授权。','Subscriptions require explicit consent.'):tr('自动订阅外发关闭。','Automatic subscription delivery is off.'));
      root.querySelectorAll('[data-im-channel]').forEach(card=>{
        const s=channelState(card.dataset.imChannel), label=card.querySelector('[data-im-state]');
        label.textContent=!s?.configured?tr('未配置','Not configured'):
          (s.enabled||s.market_subscribed)?(!data.delivery_allowed?tr('订阅保留，外发关闭','Subscribed; outbound off'):
            data.vault_state!=='ready'?tr('订阅保留，凭据不可用','Subscribed; vault unavailable'):
            s.enabled&&s.market_subscribed?tr('已订阅（投研/行情）','Research and market subscribed'):
            s.market_subscribed?tr('已订阅（行情）','Market subscribed'):tr('已订阅（投研完成）','Research subscribed')):
          s.tested?tr('已测试，未订阅','Tested; off'):tr('已加密，待测试','Encrypted; untested');
        label.dataset.on=String(!!(s?.enabled||s?.market_subscribed) && data.delivery_allowed && data.vault_state==='ready');
      });
      q('[data-im-history-note]').hidden=true;
      const list=q('[data-im-history]');list.replaceChildren();
      if(!data.deliveries.length) {const p=document.createElement('p');p.textContent=tr('暂无提醒记录。','No delivery records.');list.append(p);}
      else for(const row of data.deliveries) {
        const item=document.createElement('div');item.className='bp-im-record';
        for(const value of [names[row.channel]||tr('未知渠道','Unknown'), events[row.event]||tr('未知事件','Unknown event'), states[row.state]||tr('状态待确认','Unknown'),d.time(row.updated_at)]) {
          const cell=document.createElement('span');cell.textContent=value;item.append(cell);
        }
        list.append(item);
      }

    }
    async function update(payload) {
      if(busy||!root.isConnected)return;
      busy=true;if(payload)controls();
      try {
        const headers={'X-BP-Local':'1'};
        const opts={headers,credentials:'same-origin',mode:'same-origin',cache:'no-store',redirect:'error',signal:AbortSignal.timeout(payload?25000:10000)};
        if(payload){headers['Content-Type']='application/json';Object.assign(opts,{method:'POST',body:JSON.stringify(payload)});}
        const r=await fetch('/api/v1/notifications',opts), data=await r.json();
        if(!r.ok) throw Error(data.code||'HTTP');
        if(root.isConnected) {
          const key=JSON.stringify(data);
          if(!snapshot||key!==fingerprint||payload){paint(data);fingerprint=key;}
          if(readError){announce('');readError=false;}
          if(payload) {
            const card=root.querySelector('[data-im-channel="'+payload.channel+'"]');
            if(payload.action==='save'&&card) {
              card.querySelector('details').open=false;
              card.querySelector('summary').focus({preventScroll:true});
            }
            document.dispatchEvent(new Event('bp:im-configuration-changed'));
            announce(payload.action==='test'?tr('测试请求已提交；以记录中的平台确认状态为准。','Test queued; check provider acceptance in the history.'):tr('本地配置已更新。','Local configuration updated.'));
          }
        }
      } catch(err) {
        if(root.isConnected) {
          snapshot=null;readError=!payload;
          q('[data-im-history-note]').hidden=!q('[data-im-history]').childElementCount;
          if(payload?.action==='save') {
            const details=root.querySelector('[data-im-channel="'+payload.channel+'"] details');
            if(details)details.open=true;
          }
          announce(errors[err.message]||tr('无法确认状态，请刷新。','Could not confirm status. Refresh to check.'),true);
        }
      } finally {
        busy=false;
        if(root.isConnected) {
          const active=document.activeElement;
          controls();
          if(payload)loop?.schedule();
          if(active?.matches('[data-action]')&&active.hidden)active.closest('[data-im-channel]')?.querySelector('summary')?.focus({preventScroll:true});
        }
      }
    }
    root.addEventListener('submit',e=>{
      const card=e.target.closest('[data-im-channel]');if(!card)return;e.preventDefault();
      const key=card.dataset.imChannel,s=channelState(key);if(!s||busy)return;
      const data=new FormData(e.target);
      const payload={action:'save',channel:key,version:s.version,url:String(data.get('url')||'').trim(),secret:String(data.get('secret')||'')};
      e.target.reset();void update(payload);
    });
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');if(!b||b.disabled||busy)return;
      if(b.hasAttribute('data-im-refresh')){void update();return;}
      const key=b.closest('[data-im-channel]')?.dataset.imChannel,s=channelState(key),action=b.dataset.action;
      if(!s?.configured||!action)return;
      const payload={action,channel:key,version:s.version};
      if(action==='test'){
        if(!window.confirm(tr('将固定测试消息发送到你配置的群机器人，确认继续？','Send a fixed test message to your configured group bot?')))return;
        payload.consent=true;payload.event_id=crypto.randomUUID().replaceAll('-','');
      } else if(action==='enable'){
        if(!window.confirm(tr('允许今后每次完整投研完成向该群发送固定提醒（不包含正文或资产）？','Allow future complete research runs to send a fixed alert to this group (no report or account data)?')))return;
        payload.consent=true;
      } else if(action==='delete'&&!window.confirm(tr('删除本机加密配置并取消排队消息？','Delete encrypted configuration and cancel queued alerts?')))return;
      void update(payload);
    });
    refreshers.set(root,()=>{if(root.isConnected&&!busy)void update();});
    loop=window.BPLocalRead(root,()=>root.querySelector('details[open]')?undefined:update(),()=>snapshot?.deliveries.some(row=>row.state==='queued'||row.state==='sending')?1500:20000);
  }
  const find=()=>main.querySelectorAll('[data-notification-settings]:not([data-im-mounted])').forEach(mount);
  document.addEventListener('bp:market-alerts-changed',()=>main.querySelectorAll('[data-notification-settings]').forEach(root=>refreshers.get(root)?.()));
  new MutationObserver(find).observe(main,{childList:true,subtree:true});find();
})();

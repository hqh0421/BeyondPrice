(() => {
  'use strict';
  const endpoint = '/api/v1/live/settings';
  const originLabels = {session:'本次服务运行', managed:'启动配置', none:'未配置'};
  const forms = `
    <div class="bp-live-pref-head"><div><h2>真实数据源配置</h2><p>按来源管理密钥与开关。BTC 行情与账户读取分开配置；同花顺行情密钥不等于券商账户授权。</p></div><button type="button" data-pref-refresh>刷新状态</button></div>
    <p class="bp-live-pref-note">在此保存的设置仅在本次服务运行期间有效，刷新页面不丢失，重启服务后清除。需要长期配置时，请使用部署端受管配置。这里不会显示已保存的密钥，也不会把密钥保存在浏览器。</p>
    <p class="bp-live-pref-status" data-pref-status role="status" aria-live="polite">读取配置状态中…</p>
    <div class="bp-live-pref-grid">
      <form data-pref-form="hithink" autocomplete="off">
        <h3>同花顺 · A 股行情</h3><p class="bp-live-pref-tag" data-pref-origin="hithink"></p><p data-pref-help="hithink_broker"></p><p data-pref-standby></p>
        <label>行情 API Key<input name="key" type="password" required maxlength="2048" autocomplete="new-password" spellcheck="false"></label>
        <div class="bp-live-pref-actions"><button type="submit">保存行情密钥</button><button type="button" data-pref-reset="hithink">恢复启动配置</button></div>
      </form>
      <form data-pref-form="okx_read" autocomplete="off">
        <h3>OKX · 账户连接</h3><p class="bp-live-pref-tag" data-pref-origin="okx_read"></p><p>只填写只读权限的密钥。保存不验证账户，也不读取资产；通过「账户连接」主动发起只读查询。</p>
        <label>站点<select name="region"><option value="global">全球站</option><option value="us-au">美国 / 澳大利亚站</option><option value="eea">欧洲经济区站</option></select></label>
        <label>API Key<input name="api_key" type="password" required maxlength="2048" autocomplete="new-password" spellcheck="false"></label>
        <label>Secret Key<input name="api_secret" type="password" required maxlength="2048" autocomplete="new-password" spellcheck="false"></label>
        <label>Passphrase<input name="passphrase" type="password" required maxlength="2048" autocomplete="new-password" spellcheck="false"></label>
        <div class="bp-live-pref-actions"><button type="submit">保存只读配置</button><button type="button" data-pref-reset="okx_read">恢复启动配置</button></div>
      </form>
      <form data-pref-form="okx_public" autocomplete="off">
        <h3>OKX · 公共行情</h3><p class="bp-live-pref-tag" data-pref-origin="okx_public"></p><p>用于加密货币研究中的 BTC/USDT 现货行情，不需要账户密钥。</p>
        <label class="bp-live-pref-check"><input name="enabled" type="checkbox">启用公共行情</label>
        <div class="bp-live-pref-actions"><button type="submit">保存行情开关</button><button type="button" data-pref-reset="okx_public">恢复启动配置</button></div>
      </form>
    </div>
    <p class="bp-live-pref-note">行情留存：<span data-pref-capture>状态未知</span>。配置状态不代表服务已连通。</p>
  `;

  function mount(root) {
    root.dataset.prefMounted = 'true';
    root.classList.add('bp-live-pref');
    root.innerHTML = forms;
    const q = (selector) => root.querySelector(selector);
    const status = q('[data-pref-status]');
    const grid = q('.bp-live-pref-grid');
    const refresh = q('[data-pref-refresh]');
    let busy = false, ready = false;

    function setControls() {
      root.setAttribute('aria-busy', String(busy));
      refresh.disabled = busy;
      grid.querySelectorAll('button,input,select').forEach((item) => {
        item.disabled = busy || !ready || (item.hasAttribute('data-pref-reset') && item.dataset.active !== 'true');
      });
    }

    function paint(data) {
      if (data?.volatile !== true || !data.origins ||
        !['hithink_market','hithink_broker','okx_public','okx_read_account','market_capture'].every((name) => typeof data[name] === 'boolean')) throw Error();
      const enabled = {hithink:data.hithink_market, okx_read:data.okx_read_account, okx_public:data.okx_public};
      Object.entries(enabled).forEach(([provider, on]) => {
        const origin = ['session','managed','none'].includes(data.origins[provider]) ? data.origins[provider] : 'none';
        q('[data-pref-origin="'+provider+'"]').textContent = (provider === 'okx_public' ? (on ? '已启用' : '未启用') : (on ? '已配置，未验证' : '未配置')) + ' · ' + originLabels[origin];
        q('[data-pref-reset="'+provider+'"]').dataset.active = String(origin === 'session');
      });
      q('[name=enabled]').checked = data.okx_public;
      q('[data-pref-help=hithink_broker]').textContent = '券商账户授权：' + (data.hithink_broker ? '已由部署端配置，未验证' : '未配置') + '。行情密钥不能授权账户读取。';
      q('[data-pref-standby]').textContent = '盘中银河备源：' + (data.galaxy_quote_standby_configured === true ? '已配置本机目录，按实际行情时间校验' : '未启用') +
        '；BaoStock 日线备源：' + (data.baostock_daily === true ? '已配置本机档案，按标的和日期校验' : '未配置本机档案') + '。';
      q('[data-pref-capture]').textContent = data.market_capture ? '已由部署端启用' : '未启用';
      ready = true;
    }

    async function update(payload) {
      if (busy) return;
      busy = true;
      setControls();
      status.textContent = payload ? '应用设置中…' : '读取配置状态中…';
      const options = {credentials:'same-origin', mode:'same-origin', redirect:'error', cache:'no-store'};
      if (payload) Object.assign(options, {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
      try {
        const response = await fetch(endpoint, options);
        if (!response.ok) {
          await response.body?.cancel().catch(() => {});
          status.textContent = response.status === 403 ? '本环境不允许网页修改配置。请使用部署端配置。' :
            response.status === 400 || response.status === 422 ? '设置未保存，请检查必填项和站点选项。' :
            '未能读取或保存配置，请检查本地服务后重试。';
          return;
        }
        paint(await response.json());
        status.textContent = payload ? '配置已更新。未向数据提供商验证连通性。' : '配置状态已更新。';
        if (payload) document.dispatchEvent(new CustomEvent('bp:live-settings-changed'));
      } catch {
        status.textContent = '未能确认配置结果，请刷新状态后重试。';
      } finally {
        busy = false;
        setControls();
      }
    }

    root.addEventListener('submit', (event) => {
      const form = event.target.closest('form[data-pref-form]');
      if (!form) return;
      event.preventDefault();
      if (!ready || busy) return;
      const values = new FormData(form);
      form.querySelectorAll('input[type=password]').forEach((item) => { item.value = ''; });
      let payload;
      switch (form.dataset.prefForm) {
        case 'hithink': payload = {action:'set_hithink',key:String(values.get('key')||'').trim()}; break;
        case 'okx_read': payload = {action:'set_okx_read',region:values.get('region'),api_key:String(values.get('api_key')||'').trim(),
          api_secret:String(values.get('api_secret')||''),passphrase:String(values.get('passphrase')||''),simulated:false}; break;
        case 'okx_public': payload = {action:'set_okx_public',enabled:values.has('enabled')}; break;
        default: return;
      }
      if (['key','api_key','api_secret','passphrase'].some((key) => key in payload && !payload[key]?.trim())) {
        status.textContent = '请填写必填的密钥字段。';
        return;
      }
      void update(payload);
    });
    root.addEventListener('click', (event) => {
      const button = event.target.closest('button');
      if (!button || button.disabled || busy) return;
      if (button.hasAttribute('data-pref-refresh')) void update();
      const provider = button.dataset.prefReset;
      if (['hithink','okx_read','okx_public'].includes(provider)) void update({action:'reset_'+provider});
    });
    void update();
  }

  const main = document.getElementById('body');
  if (!main) return;
  const find = () => main.querySelectorAll('[data-live-settings]:not([data-pref-mounted])').forEach(mount);
  new MutationObserver(find).observe(main, {childList:true,subtree:true});
  find();
})();

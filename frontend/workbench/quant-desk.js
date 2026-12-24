'use strict';
window.MakeQuantDesk = function ({ body }) {
  const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let tab = 'ashare';
  let statusText = '';
  let deskData = null;
  let botData = null;
  let sellResult = null;
  let labData = null;
  let labSymbol = '600519.SH';
  let labFreq = '1d';
  let busy = false;

  async function api(url, payload) {
    const init = { mode: 'same-origin', credentials: 'same-origin', cache: 'no-store' };
    if (payload) {
      Object.assign(init, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    }
    const r = await fetch(url, init);
    return r.json();
  }

  function paintAshare() {
    const d = deskData || {};
    const alloc = d.allocation || {};
    const stats = d.stats || {};
    const risk = d.risk_guard || {};
    const holdings = d.holdings || [];
    const trades = d.trades || [];
    const rules = d.alert_rules || [];
    const kpis = (alloc.pools || []).map(p =>
      `<div class="qw-kpi"><small>${esc(p.label)} (目标 ${p.target_pct}%)</small><strong>${p.actual_pct}%</strong><small>${p.count}/${p.max_positions} 只 · ${p.value} 元</small></div>`
    ).join('') + `<div class="qw-kpi"><small>可用现金 (下限 ${alloc.cash_min_pct ?? 10}%)</small><strong>${alloc.cash_pct ?? '—'}%</strong><small>已实现 ${stats.realized_pnl ?? 0} 元</small></div>`;

    const hRows = holdings.map(h =>
      `<tr><td>${esc(h.symbol)}</td><td>${esc(h.name)}</td><td>${esc(h.pool || '未归池')}</td><td>${h.shares}</td><td>${h.cost}</td><td><button type="button" class="outline" data-dk-sell="${esc(h.symbol)}" data-cost="${h.cost}" data-shares="${h.shares}">卖出目标</button></td></tr>`
    ).join('');
    const tRows = trades.slice(0, 25).map(t =>
      `<tr><td>${esc(t.trade_date)}</td><td>${esc(t.symbol)}</td><td>${t.side === 'buy' ? '买入' : t.side === 'sell' ? '卖出' : '调整'}</td><td>${t.shares}</td><td>${t.price ?? '—'}</td><td>${t.fee}</td><td>${t.realized_pnl ?? '—'}</td></tr>`
    ).join('');
    const rRows = rules.map(r =>
      `<tr><td>${esc(r.symbol)}</td><td>${esc(r.condition)}</td><td>${esc(r.threshold)}</td><td><button type="button" class="outline" data-dk-del-rule="${esc(r.id)}">删除</button></td></tr>`
    ).join('');
    const sellBox = sellResult?.ok ? `<div class="qw-banner"><div><strong>${esc(sellResult.symbol)} 卖出阶梯</strong> · 现价 ${sellResult.current_price} · 止损 <b>${sellResult.stop_loss.price}</b> (${sellResult.stop_loss.distance_pct}%) · ${sellResult.targets.map(x => `${x.level}:${x.price}(+${x.upside_pct}%)`).join(' / ')}</div></div>` : '';

    return `<div class="qw-kpi-strip">${kpis}</div>
    ${(alloc.issues || []).length ? `<div class="qw-banner"><span class="qw-badge qw-badge-warn">风控提示</span><span>${esc(alloc.issues.join('；'))}</span></div>` : ''}
    ${sellBox}
    <div class="qw-grid-2">
      <div class="qw-card">
        <h3>录入成交流水 / 预警</h3>
        <form class="qw-form-grid" data-dk-form="trade">
          <label class="qw-field">代码<input name="symbol" value="600519.SH" required></label>
          <label class="qw-field">方向<select name="side"><option value="buy">买入</option><option value="sell">卖出</option></select></label>
          <label class="qw-field">股数<input name="shares" type="number" step="100" value="100" required></label>
          <label class="qw-field">成交价<input name="price" type="number" step="0.01" placeholder="必填" required></label>
          <label class="qw-field">所属池<select name="pool"><option value="">不修改</option><option value="dividend">股息红利</option><option value="value">低估价值</option><option value="long_track">长赛道成长</option><option value="catalyst">催化波段</option></select></label>
          <label class="qw-field">备注<input name="note" placeholder="可选"></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="primary">记录成交</button><button type="button" class="outline" data-dk-act="scan_now">立即巡检</button><button type="button" class="outline" data-dk-act="backup">数据库备份</button></div>
        </form>
        <form class="qw-form-grid" data-dk-form="alert">
          <label class="qw-field">预警代码<input name="symbol" value="600519.SH" required></label>
          <label class="qw-field">条件<select name="condition"><option value="price_above">价≥</option><option value="price_below">价≤</option><option value="pct_change_up">涨≥%</option><option value="pct_change_down">跌≥%</option></select></label>
          <label class="qw-field">阈值<input name="threshold" type="number" step="0.01" required></label>
          <label class="qw-field">说明<input name="note" placeholder="可选"></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="outline">添加预警规则</button><button type="button" class="outline" data-dk-act="test_notify">测试推送</button></div>
        </form>
        <form class="qw-form-grid" data-dk-form="override">
          <label class="qw-field">时间止损豁免代码<input name="symbol" value="600519.SH" required></label>
          <label class="qw-field">豁免天数<input name="days" type="number" value="20" min="1" max="30"></label>
          <label class="qw-field">理由<input name="reason" placeholder="例如：业绩预告催化" required></label>
          <label class="qw-field">依据<input name="basis" placeholder="公告/研报" required></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="outline">登记时间止损豁免</button></div>
        </form>
        <form class="qw-form-grid" data-dk-form="settings">
          <label class="qw-field">推送渠道<select name="notify_channel"><option value="dingtalk">钉钉</option><option value="feishu">飞书</option><option value="wecom">企微</option></select></label>
          <label class="qw-field">Webhook URL<input name="webhook_url" placeholder="https://oapi.dingtalk.com/..."></label>
          <label class="qw-field">加签密钥<input name="webhook_secret" type="password" placeholder="可选"></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="outline">保存推送设置</button></div>
        </form>
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>代码</th><th>条件</th><th>阈值</th><th>操作</th></tr></thead><tbody>${rRows || '<tr><td colspan="4">暂无规则</td></tr>'}</tbody></table></div>
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </div>
      <div class="qw-card">
        <div class="qw-card-head"><h3>持仓与纪律诊断</h3><small>胜率 ${stats.win_rate_pct ?? '—'}% · 盈亏比 ${stats.profit_loss_ratio ?? '—'} · 守规率 ${stats.compliance_pct ?? '—'}%</small></div>
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>代码</th><th>名称</th><th>资金池</th><th>股数</th><th>成本</th><th>操作</th></tr></thead><tbody>${hRows || '<tr><td colspan="6">暂无持仓，录入成交后自动生成</td></tr>'}</tbody></table></div>
        <h3>成交流水</h3>
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>日期</th><th>代码</th><th>方向</th><th>股数</th><th>价格</th><th>费用</th><th>已实现</th></tr></thead><tbody>${tRows || '<tr><td colspan="7">暂无成交</td></tr>'}</tbody></table></div>
        <small>备份快照：${esc((d.backups || []).slice(0, 3).join('、') || '暂无')} · 集中度${risk.concentration?.ok === false ? '超限' : '正常'}</small>
      </div>
    </div>`;
  }

  function paintCrypto() {
    const b = botData || {};
    const g = b.guardrails || {};
    const demo = b.demo || {};
    const live = b.live || {};
    const gate = (live.gate_checklist || []).map(x => `<li><span class="qw-badge ${x.ok ? 'qw-badge-ok' : 'qw-badge-warn'}">${x.ok ? '通过' : '待满足'}</span><span>${esc(x.label)}</span></li>`).join('');
    const auditRows = (b.audit_recent || []).slice(0, 20).map(a =>
      `<tr><td>${esc((a.ts || '').slice(11, 19))}</td><td>${esc(a.env)}</td><td>${esc(a.action)}</td><td>${esc(a.status)}</td><td>${esc(a.trace_id)}</td></tr>`
    ).join('');
    const sleeveRows = [...(demo.sleeves || []), ...(live.sleeves || [])].map(s =>
      `<tr><td>${esc(s.key)}</td><td>${s.side > 0 ? '多' : '空'}</td><td>${s.units}</td><td>${s.sl_px} / ${s.tp_px}</td></tr>`
    ).join('');

    return `<div class="qw-banner">
      <div><strong>硬风控护栏</strong> · 最大杠杆 ${g.max_leverage ?? 10}x · 强平缓冲 ≥ ${g.liquidation_buffer_x ?? 3}x 止损距 · 日亏熔断 ${g.daily_loss_circuit_pct ?? 10}%</div>
      <span class="qw-badge ${live.mode === 'running' ? 'qw-badge-risk' : 'qw-badge-ok'}">实盘状态：${live.mode === 'running' ? '受控运行' : live.mode === 'exiting' ? '只平不开' : '待命（默认关闭）'}</span>
    </div>
    <div class="qw-grid-3">
      <div class="qw-card">
        <h3>模拟盘与实盘密钥</h3>
        <form class="qw-form-grid" data-dk-form="bot-keys">
          <label class="qw-field qw-field-full">环境<select name="env"><option value="demo">模拟盘 (Demo)</option><option value="live">实盘 (Live)</option></select></label>
          <label class="qw-field qw-field-full">API Key<input name="api_key" type="password" required></label>
          <label class="qw-field qw-field-full">Secret Key<input name="api_secret" type="password" required></label>
          <label class="qw-field qw-field-full">Passphrase<input name="passphrase" type="password" required></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="primary">加密保存密钥</button><button type="button" class="outline" data-bot-probe="demo">自检模拟盘</button><button type="button" class="outline" data-bot-probe="live">自检实盘</button></div>
        </form>
        <small>模拟盘：${demo.keys_configured ? esc(demo.key_masked) : '未配置'} · 实盘：${live.keys_configured ? esc(live.key_masked) : '未配置'}</small>
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </div>
      <div class="qw-card">
        <h3>启停控制与上线门控</h3>
        <div class="qw-actions">
          <button type="button" class="outline" data-bot-demo="${demo.running ? '0' : '1'}">${demo.running ? '停止模拟盘' : '启动模拟盘'}</button>
          <button type="button" class="outline" data-bot-once="demo">模拟盘执行一轮</button>
          <button type="button" class="outline" data-bot-clear="demo">解除熔断</button>
        </div>
        <div class="qw-actions">
          <button type="button" class="outline" data-bot-live="standby">实盘待命</button>
          <button type="button" class="outline" data-bot-live="exiting">实盘只平</button>
          <button type="button" class="primary" data-bot-live="running">受控运行</button>
        </div>
        <div class="qw-actions">
          <button type="button" class="outline" data-bot-flatten="demo">模拟盘一键平仓</button>
          <button type="button" class="outline" data-bot-flatten="live">实盘一键平仓</button>
        </div>
        <ul class="qw-checklist">${gate}</ul>
        <h3>虚拟子仓 (Sleeves)</h3>
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>策略</th><th>方向</th><th>张数</th><th>止损/止盈</th></tr></thead><tbody>${sleeveRows || '<tr><td colspan="4">当前无子仓</td></tr>'}</tbody></table></div>
      </div>
      <div class="qw-card">
        <h3>审计时间线 (trace_id)</h3>
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>时间</th><th>环境</th><th>动作</th><th>状态</th><th>追踪号</th></tr></thead><tbody>${auditRows || '<tr><td colspan="5">暂无审计记录</td></tr>'}</tbody></table></div>
      </div>
    </div>`;
  }

  function paint() {
    body.innerHTML = `<section class="qw-shell" data-quant-desk>
      <header class="qw-head">
        <div><p class="eyebrow">价格之外</p><h1 id="page-title">实盘与台账</h1></div>
        <div class="qw-tabs" role="group" aria-label="控制台切换">
          <button type="button" data-dk-tab="ashare" aria-pressed="${tab === 'ashare'}">A 股台账与预警</button>
          <button type="button" data-dk-tab="crypto" aria-pressed="${tab === 'crypto'}">BTC 自动交易机器人</button>
        </div>
      </header>
      ${tab === 'ashare' ? paintAshare() : paintCrypto()}
    </section>`;
  }

  async function refresh() {
    try {
      const [d, b] = await Promise.all([api('/api/v1/stock/desk'), api('/api/v1/crypto/bot')]);
      if (d?.ok) deskData = d;
      if (b?.ok) botData = b;
    } catch {}
    paint();
  }

  function paintLab() {
    const k = labData?.klines || {};
    const chip = labData?.chip || {};
    const ind = labData?.industry || {};
    const prof = labData?.profile || {};
    const sent = labData?.sentiment || {};
    const fv = labData?.filing || {};
    const bars = (k.bars || []).slice(-10).reverse();
    const kRows = bars.map(b => `<tr><td>${esc(b.date)}</td><td>${esc(b.close)}</td><td>${esc(b.ma5 ?? '—')}</td><td>${esc(b.ma20 ?? '—')}</td><td>${esc(b.rsi14 ?? '—')}</td></tr>`).join('');
    body.innerHTML = `<section class="qw-shell" data-quant-lab>
      <header class="qw-head">
        <div><p class="eyebrow">价格之外</p><h1 id="page-title">证据对照</h1></div>
        <form class="qw-actions" data-dk-form="lab-query">
          <input name="symbol" value="${esc(labSymbol)}" placeholder="600519.SH" class="qw-field">
          <select name="frequency" class="qw-field">
            <option value="1d" ${labFreq === '1d' ? 'selected' : ''}>日线 1d</option>
            <option value="1w" ${labFreq === '1w' ? 'selected' : ''}>周线 1w</option>
            <option value="1M" ${labFreq === '1M' ? 'selected' : ''}>月线 1M</option>
            <option value="60m" ${labFreq === '60m' ? 'selected' : ''}>60m</option>
            <option value="30m" ${labFreq === '30m' ? 'selected' : ''}>30m</option>
            <option value="15m" ${labFreq === '15m' ? 'selected' : ''}>15m</option>
            <option value="5m" ${labFreq === '5m' ? 'selected' : ''}>5m</option>
            <option value="1m" ${labFreq === '1m' ? 'selected' : ''}>1m</option>
          </select>
          <button type="submit" class="primary">刷新对照</button>
        </form>
      </header>
      <p class="qw-status" role="status">${esc(statusText)}</p>
      <div class="qw-grid-3">
        <div class="qw-card">
          <h3>多周期 K 线与筹码分布</h3>
          <small>数据源：${esc(k.source || '—')} · 获利盘 ${esc(chip.profit_ratio_pct ?? '—')}% · 集中度 ${esc(chip.concentration_90 ?? '—')}% · 均成本 ${esc(chip.avg_cost ?? '—')}</small>
          <div class="qw-scroll"><table class="qw-table"><thead><tr><th>日期</th><th>收盘</th><th>MA5</th><th>MA20</th><th>RSI14</th></tr></thead><tbody>${kRows || '<tr><td colspan="5">暂无 K 线数据</td></tr>'}</tbody></table></div>
        </div>
        <div class="qw-card">
          <h3>行业估值分位、高管增减持与披露截止</h3>
          <small>行业：${esc(ind.industry || '—')} · PE 分位 ${esc(ind.pe_percentile ?? '—')}% · 高管变动 ${esc((prof.holder_changes || []).length)} 条</small>
          <p class="sub">巨潮披露版本：${esc(fv?.latest?.title || fv?.status || '待核验')} (${esc(fv?.as_of || new Date().toISOString().slice(0, 10))})</p>
          <div class="qw-scroll"><table class="qw-table"><thead><tr><th>日期</th><th>变动人</th><th>方向/股数</th></tr></thead><tbody>${(prof.holder_changes || []).slice(0, 6).map(x => `<tr><td>${esc(x.date)}</td><td>${esc(x.person)}</td><td>${esc(x.change)}</td></tr>`).join('') || '<tr><td colspan="3">暂无近期记录</td></tr>'}</tbody></table></div>
        </div>
        <div class="qw-card">
          <h3>市场情绪周期与温度</h3>
          <div class="qw-kpi-strip">
            <div class="qw-kpi"><small>情绪阶段</small><strong>${esc(sent.phase || '—')}</strong></div>
            <div class="qw-kpi"><small>涨停/跌停</small><strong>${esc(sent.limit_up ?? '—')} / ${esc(sent.limit_down ?? '—')}</strong></div>
            <div class="qw-kpi"><small>最高连板</small><strong>${esc(sent.max_streak ?? '—')}</strong></div>
          </div>
          <p class="sub">${esc(sent.summary || '基于本机公开行情计算的涨跌停与连板情绪快照。')}</p>
        </div>
      </div>
    </section>`;
  }

  async function drawLab() {
    paintLab();
    const today = new Date().toISOString().slice(0, 10);
    statusText = `正在拉取 ${labSymbol} 多维证据…`; paintLab();
    try {
      const [klines, chip, industry, profile, sentiment, filing] = await Promise.all([
        api('/api/v1/stock/analytics', { action: 'klines', symbol: labSymbol, frequency: labFreq, limit: 120 }).catch(() => ({})),
        api('/api/v1/stock/analytics', { action: 'chip', symbol: labSymbol }).catch(() => ({})),
        api('/api/v1/stock/analytics', { action: 'industry_valuation', symbol: labSymbol }).catch(() => ({})),
        api('/api/v1/stock/analytics', { action: 'profile_holders', symbol: labSymbol, days: 90 }).catch(() => ({})),
        api('/api/v1/stock/analytics', { action: 'sentiment' }).catch(() => ({})),
        api(`/api/v1/filing-version?symbol=${encodeURIComponent(labSymbol)}&as_of=${today}`).catch(() => ({})),
      ]);
      labData = { klines, chip, industry, profile, sentiment, filing };
      statusText = `已更新 ${labSymbol} (${labFreq})`;
    } catch (e) { statusText = e.message; }
    paintLab();
  }

  async function draw() {
    paint();
    await refresh();
  }

  body.addEventListener('click', async e => {
    const root = body.querySelector('[data-quant-desk]');
    if (!root || busy) return;
    const tBtn = e.target.closest('[data-dk-tab]');
    if (tBtn) { tab = tBtn.dataset.dkTab; statusText = ''; paint(); return; }
    const sellBtn = e.target.closest('[data-dk-sell]');
    if (sellBtn) {
      statusText = '正在测算卖出阶梯…'; paint();
      sellResult = await api('/api/v1/stock/desk', { action: 'sell_targets', symbol: sellBtn.dataset.dkSell, cost: Number(sellBtn.dataset.cost), shares: Number(sellBtn.dataset.shares) });
      statusText = sellResult?.ok ? '卖出目标阶梯已更新' : (sellResult?.error || '测算失败');
      paint(); return;
    }
    const delBtn = e.target.closest('[data-dk-del-rule]');
    if (delBtn) {
      await api('/api/v1/stock/desk', { action: 'alert_rules', delete_id: delBtn.dataset.dkDelRule });
      await refresh(); return;
    }
    const actBtn = e.target.closest('[data-dk-act]');
    if (actBtn) {
      const res = await api('/api/v1/stock/desk', { action: actBtn.dataset.dkAct });
      statusText = res?.ok ? `操作完成（${actBtn.dataset.dkAct}）` : (res?.error || '操作失败');
      await refresh(); return;
    }
    const probeBtn = e.target.closest('[data-bot-probe]');
    if (probeBtn) {
      const res = await api('/api/v1/crypto/bot', { action: 'probe_keys', env: probeBtn.dataset.botProbe });
      statusText = res?.ok ? `互锁校验通过：${res.detected}` : (res?.error || `检测到 ${res?.detected}`);
      await refresh(); return;
    }
    const demoBtn = e.target.closest('[data-bot-demo]');
    if (demoBtn) {
      await api('/api/v1/crypto/bot', { action: 'demo_control', running: demoBtn.dataset.botDemo === '1' });
      await refresh(); return;
    }
    const onceBtn = e.target.closest('[data-bot-once]');
    if (onceBtn) {
      const res = await api('/api/v1/crypto/bot', { action: 'run_once', env: onceBtn.dataset.botOnce });
      statusText = res?.ok ? `执行完成：档位 ${res.gear || 'pause'}` : (res?.error || '执行未通过');
      await refresh(); return;
    }
    const clrBtn = e.target.closest('[data-bot-clear]');
    if (clrBtn) {
      await api('/api/v1/crypto/bot', { action: 'clear_halt', env: clrBtn.dataset.botClear });
      await refresh(); return;
    }
    const liveBtn = e.target.closest('[data-bot-live]');
    if (liveBtn) {
      const res = await api('/api/v1/crypto/bot', { action: 'live_mode', mode: liveBtn.dataset.botLive });
      statusText = res?.ok ? `实盘状态已更新为 ${res.live_mode}` : (res?.error || '切换失败');
      await refresh(); return;
    }
    const flatBtn = e.target.closest('[data-bot-flatten]');
    if (flatBtn) {
      const env = flatBtn.dataset.botFlatten;
      if (!window.confirm(`确认对 ${env === 'live' ? '实盘' : '模拟盘'} 执行一键保护平仓？`)) return;
      const res = await api('/api/v1/crypto/bot', { action: 'flatten', env, reason: '人工一键保护平仓' });
      statusText = res?.ok ? `已执行平仓 (数量 ${res.closed_units ?? 0})` : (res?.error || '平仓失败');
      await refresh();
    }
  });

  body.addEventListener('submit', async e => {
    const f = e.target.closest('[data-dk-form]');
    if (!f) return;
    e.preventDefault();
    const fd = new FormData(f);
    if (f.dataset.dkForm === 'lab-query') {
      labSymbol = String(fd.get('symbol') || '600519.SH').trim().toUpperCase();
      labFreq = String(fd.get('frequency') || '1d');
      await drawLab();
      return;
    }
    let res;
    if (f.dataset.dkForm === 'trade') {
      res = await api('/api/v1/stock/desk', { action: 'trade', symbol: fd.get('symbol'), side: fd.get('side'), shares: Number(fd.get('shares')), price: Number(fd.get('price')), pool: fd.get('pool'), note: fd.get('note') });
    } else if (f.dataset.dkForm === 'alert') {
      res = await api('/api/v1/stock/desk', { action: 'alert_rules', symbol: fd.get('symbol'), condition: fd.get('condition'), threshold: Number(fd.get('threshold')), note: fd.get('note') });
    } else if (f.dataset.dkForm === 'override') {
      res = await api('/api/v1/stock/desk', { action: 'time_stop_override', symbol: fd.get('symbol'), days: Number(fd.get('days') || 20), reason: fd.get('reason'), basis: fd.get('basis') });
    } else if (f.dataset.dkForm === 'settings') {
      res = await api('/api/v1/stock/desk', { action: 'settings', settings: { notify_channel: fd.get('notify_channel'), webhook_url: fd.get('webhook_url'), webhook_secret: fd.get('webhook_secret') } });
    } else if (f.dataset.dkForm === 'bot-keys') {
      res = await api('/api/v1/crypto/bot', { action: 'save_keys', env: fd.get('env'), api_key: fd.get('api_key'), api_secret: fd.get('api_secret'), passphrase: fd.get('passphrase') });
    }
    statusText = res?.ok ? '已保存' : (res?.error || '操作失败');
    await refresh();
  });

  return { draw, drawLab };
};

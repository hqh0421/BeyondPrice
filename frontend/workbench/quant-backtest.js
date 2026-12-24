'use strict';
window.MakeQuantBacktest = function ({ body }) {
  const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let mode = 'ashare';
  let busy = false;
  let statusText = '';
  let lastAshare = null;
  let lastBtc = null;
  let presets = [];

  const BTC_STRATEGIES = [
    ['ma_cross:both', '双均线趋势跟随 (多空)'], ['rsi_revert:long', 'RSI 均值回归 (仅多)'],
    ['bollinger:both', '布林带回归 (多空)'], ['breakout:both', '唐奇安突破 (多空)'],
    ['macd_hist:both', 'MACD 柱动量 (多空)'], ['rsi2_revert:long', 'RSI(2) 超短回归 (仅多)'],
    ['roc_momentum:both', '动量追势 (多空)'], ['dip_revert:long', '超跌反弹组合 (仅多)'],
    ['rip_fade:both', '超涨回落组合 (多空)'], ['spike_revert:both', '放量高潮反转 (多空)'],
    ['burst_fade:both', '急波动逆势 (多空)'],
  ];

  async function api(url, payload) {
    const init = { mode: 'same-origin', credentials: 'same-origin', cache: 'no-store' };
    if (payload) {
      Object.assign(init, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    }
    const r = await fetch(url, init);
    return r.json();
  }

  function svgEquity(points) {
    if (!Array.isArray(points) || points.length < 2) {
      return '<div class="qw-banner">运行回测后在此展示策略净值与基准对照曲线</div>';
    }
    const W = 720, H = 200, P = 18;
    const vals = points.flatMap(p => [Number(p.strategy || 1), Number(p.benchmark || 1)]);
    const lo = Math.min(...vals), hi = Math.max(...vals);
    const span = Math.max(hi - lo, 0.005);
    const xAt = i => P + (i / (points.length - 1)) * (W - 2 * P);
    const yAt = v => H - P - ((v - lo) / span) * (H - 2 * P);
    const sPath = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(Number(p.strategy || 1)).toFixed(1)}`).join(' ');
    const bPath = points.map((p, i) => `${i === 0 ? 'M' : 'L'}${xAt(i).toFixed(1)},${yAt(Number(p.benchmark || 1)).toFixed(1)}`).join(' ');
    return `<div class="qw-chart-legend"><span><i class="qw-dot-strat"></i>策略净值</span><span><i class="qw-dot-bench"></i>对比基准</span><small>区间 ${lo.toFixed(3)} ~ ${hi.toFixed(3)}</small></div>` +
      `<svg class="qw-chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="净值曲线"><path d="${bPath}" fill="none" stroke="#9aa2a4" stroke-width="1.6" stroke-dasharray="4 3"/><path d="${sPath}" fill="none" stroke="#1e2426" stroke-width="2.1"/></svg>`;
  }

  function kpiCard(label, value, cls = '') {
    return `<div class="qw-kpi"><small>${esc(label)}</small><strong class="${cls}">${esc(value)}</strong></div>`;
  }

  function paintAshare() {
    const r = lastAshare;
    const opts = presets.map(p => `<option value="${esc(p.id)}">${esc(p.name)}</option>`).join('');
    const kpis = r && r.ok ? [
      kpiCard('总收益率', `${r.metrics.total_return_pct}%`, r.metrics.total_return_pct >= 0 ? 'qw-pos' : 'qw-neg'),
      kpiCard('年化收益', `${r.metrics.annual_return_pct}%`),
      kpiCard('最大回撤', `${r.metrics.max_drawdown_pct}%`),
      kpiCard('夏普比率', r.metrics.sharpe ?? '—'),
      kpiCard('胜率 / 笔数', `${r.metrics.win_rate_pct ?? '—'}% / ${r.metrics.trade_count}`),
      kpiCard('Alpha / Beta', `${r.metrics.alpha_pct ?? '—'}% / ${r.metrics.beta ?? '—'}`),
    ].join('') : '';
    const trades = (r?.trades || []).slice(-40).reverse().map(t =>
      `<tr><td>${esc(t.date)}</td><td>${t.side === 'buy' ? '买入' : '卖出'}</td><td>${esc(t.price)}</td><td>${esc(t.shares)}</td><td>${esc(t.fee)}</td><td>${t.pnl_pct == null ? '—' : esc(t.pnl_pct + '%')}</td></tr>`
    ).join('');
    return `<div class="qw-grid-2">
      <form class="qw-card" data-bt-form="ashare">
        <div class="qw-card-head"><h2>回测参数</h2><span class="qw-badge">T+1 · 真实税费</span></div>
        <div class="qw-form-grid">
          <label class="qw-field">股票代码<input name="symbol" value="600519.SH" required></label>
          <label class="qw-field">对比基准<select name="benchmark"><option value="hs300">沪深300</option><option value="zz500">中证500</option><option value="sh">上证指数</option><option value="sz">深证成指</option></select></label>
          <label class="qw-field">初始资金 (元)<input name="capital" type="number" value="100000" min="1000"></label>
          <label class="qw-field">仓位比例<input name="position_pct" type="number" step="0.05" value="1.0" min="0.05" max="1"></label>
          <label class="qw-field qw-field-full">策略模板<select name="preset"><option value="">自定义表达式</option>${opts}</select></label>
          <label class="qw-field qw-field-full">入场表达式<input name="entry_expr" value="CROSS(MA5, MA20)" required></label>
          <label class="qw-field qw-field-full">出场表达式<input name="exit_expr" value="close < MA20"></label>
        </div>
        <div class="qw-actions">
          <button type="submit" class="primary"${busy ? ' disabled' : ''}>${busy ? '计算中…' : '运行 A 股回测'}</button>
          <button type="button" class="outline" data-bt-save-strat>保存到策略库</button>
        </div>
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </form>
      <div class="qw-card">
        <div class="qw-card-head"><h2>绩效与净值对照</h2>${r?.ok ? `<small>${esc(r.start_date)} → ${esc(r.end_date)} · 封板阻断买 ${r.constraints.blocked_buy_count} / 卖 ${r.constraints.blocked_sell_count}</small>` : ''}</div>
        ${kpis ? `<div class="qw-kpi-strip">${kpis}</div>` : ''}
        ${svgEquity(r?.equity)}
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>日期</th><th>方向</th><th>成交价</th><th>股数</th><th>费用</th><th>单笔盈亏</th></tr></thead><tbody>${trades || '<tr><td colspan="6">暂无成交流水</td></tr>'}</tbody></table></div>
      </div>
    </div>`;
  }

  function paintBtc() {
    const r = lastBtc;
    const sp = r?.ok ? r.splits : null;
    const kpis = sp ? [
      kpiCard('全样本净收益', `${(sp.full.net_return * 100).toFixed(2)}%`, sp.full.net_return >= 0 ? 'qw-pos' : 'qw-neg'),
      kpiCard('训练段 (60%)', `${(sp.train.net_return * 100).toFixed(2)}%`),
      kpiCard('验证段 (20%)', `${(sp.valid.net_return * 100).toFixed(2)}%`),
      kpiCard('封存留出 (20%)', `${(sp.holdout.net_return * 100).toFixed(2)}%`),
      kpiCard('最大回撤 / 笔数', `${(sp.full.max_dd * 100).toFixed(2)}% / ${sp.full.trades}`),
      kpiCard('Alpha / Beta', `${(sp.full.alpha_ann * 100).toFixed(1)}% / ${sp.full.beta}`),
    ].join('') : '';
    const trades = (r?.trades || []).slice(-40).reverse().map(t =>
      `<tr><td>${esc(new Date(t.ts).toISOString().slice(0, 16).replace('T', ' '))}</td><td>${esc(t.side)}</td><td>${esc(t.price)}</td><td>${t.pnl_pct == null ? '—' : esc(t.pnl_pct + '%')}</td></tr>`
    ).join('');
    return `<div class="qw-grid-2">
      <form class="qw-card" data-bt-form="btc">
        <div class="qw-card-head"><h2>BTC 费后回测</h2><span class="qw-badge">60/20/20 分段</span></div>
        <div class="qw-form-grid">
          <label class="qw-field qw-field-full">策略 (11 种)<select name="key">${BTC_STRATEGIES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select></label>
          <label class="qw-field">K线周期<select name="bar"><option value="15m">15m</option><option value="1H" selected>1H</option><option value="4H">4H</option><option value="1D">1D</option></select></label>
          <label class="qw-field">止损/止盈档<select name="stops"><option value="0.5,1.0">紧 (0.5%/1%)</option><option value="1.0,2.0" selected>标准 (1%/2%)</option><option value="2.0,4.0">宽 (2%/4%)</option><option value="4.0,8.0">趋势 (4%/8%)</option></select></label>
          <label class="qw-field qw-field-full">自定义参数 (JSON)<input name="params" value="{}"></label>
        </div>
        <div class="qw-actions">
          <button type="submit" class="primary"${busy ? ' disabled' : ''}>${busy ? '回测中…' : '运行 BTC 回测'}</button>
        </div>
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </form>
      <div class="qw-card">
        <div class="qw-card-head"><h2>费后净值与分段检验</h2>${r?.ok ? `<small>样本 ${r.bars} 根 · 含双边手续费与滑点</small>` : ''}</div>
        ${kpis ? `<div class="qw-kpi-strip">${kpis}</div>` : ''}
        ${svgEquity(r?.equity)}
        <div class="qw-scroll"><table class="qw-table"><thead><tr><th>时间 (UTC)</th><th>动作</th><th>价格</th><th>净盈亏</th></tr></thead><tbody>${trades || '<tr><td colspan="4">暂无交易记录</td></tr>'}</tbody></table></div>
      </div>
    </div>`;
  }

  function paint() {
    body.innerHTML = `<section class="qw-shell" data-quant-backtest>
      <header class="qw-head">
        <div><p class="eyebrow">价格之外</p><h1 id="page-title">回测中心</h1></div>
        <div class="qw-tabs" role="group" aria-label="回测市场">
          <button type="button" data-bt-tab="ashare" aria-pressed="${mode === 'ashare'}">A 股表达式回测</button>
          <button type="button" data-bt-tab="btc" aria-pressed="${mode === 'btc'}">BTC 11 策略费后回测</button>
        </div>
      </header>
      ${mode === 'ashare' ? paintAshare() : paintBtc()}
    </section>`;
  }

  async function draw() {
    paint();
    try {
      const data = await api('/api/v1/stock/backtest');
      if (data?.ok) { presets = data.strategies || []; paint(); }
    } catch {}
  }

  body.addEventListener('click', async e => {
    const root = body.querySelector('[data-quant-backtest]');
    if (!root) return;
    const tab = e.target.closest('[data-bt-tab]');
    if (tab) { mode = tab.dataset.btTab; statusText = ''; paint(); return; }
    if (e.target.closest('[data-bt-save-strat]')) {
      const f = root.querySelector('[data-bt-form="ashare"]');
      if (!f) return;
      const fd = new FormData(f);
      const name = window.prompt('请输入策略名称：', '自定义均线策略');
      if (!name) return;
      const res = await api('/api/v1/stock/backtest', { action: 'save_strategy', name, entry_expr: fd.get('entry_expr'), exit_expr: fd.get('exit_expr') });
      statusText = res?.ok ? '策略已保存到策略库' : (res?.error || '保存失败');
      if (res?.strategies) presets = res.strategies;
      paint();
    }
  });

  body.addEventListener('change', e => {
    const sel = e.target.closest('[data-bt-form="ashare"] [name="preset"]');
    if (!sel) return;
    const p = presets.find(x => x.id === sel.value);
    if (!p) return;
    const f = sel.closest('form');
    f.entry_expr.value = p.entry_expr;
    f.exit_expr.value = p.exit_expr;
  });

  body.addEventListener('submit', async e => {
    const f = e.target.closest('[data-bt-form]');
    if (!f || busy) return;
    e.preventDefault();
    busy = true;
    statusText = '正在执行回测…';
    const fd = new FormData(f);
    try {
      if (f.dataset.btForm === 'ashare') {
        const res = await api('/api/v1/stock/backtest', {
          action: 'run', symbol: fd.get('symbol'), benchmark: fd.get('benchmark'),
          capital: Number(fd.get('capital')), position_pct: Number(fd.get('position_pct')),
          entry_expr: fd.get('entry_expr'), exit_expr: fd.get('exit_expr'),
        });
        lastAshare = res;
        statusText = res?.ok ? '回测完成' : (res?.error || '回测失败');
      } else {
        let params = {};
        try { params = JSON.parse(String(fd.get('params') || '{}')); } catch { throw Error('参数 JSON 格式无效'); }
        const stops = String(fd.get('stops') || '1.0,2.0').split(',').map(Number);
        const res = await api('/api/v1/crypto/intel', {
          action: 'backtest', key: fd.get('key'), bar: fd.get('bar'), stops, params,
        });
        lastBtc = res;
        statusText = res?.ok ? 'BTC 回测完成' : (res?.error || '回测失败');
      }
    } catch (err) {
      statusText = err?.message || '请求失败';
    } finally {
      busy = false;
      paint();
    }
  });

  return { draw };
};

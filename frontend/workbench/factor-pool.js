'use strict';
window.MakeFactorPool = function ({ body }) {
  const esc = v => String(v ?? '—').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  let tab = 'factors';
  let statusText = '';
  let poolData = null;
  let corrData = null;
  let intelData = null;
  let evoData = null;
  let toolResult = null;
  let profiles = [];
  let selected = new Set();
  let busy = false;

  async function api(url, payload) {
    const init = { mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error' };
    if (payload !== undefined) {
      Object.assign(init, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
    }
    const r = await fetch(url, init);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data?.error?.message || data?.error || data?.message || '操作失败');
    return data;
  }

  function badgeCls(verdict) {
    if (!verdict) return 'qw-badge';
    if (verdict.includes('有效候选') || verdict.includes('proven')) return 'qw-badge qw-badge-ok';
    if (verdict.includes('过拟合') || verdict.includes('反向') || verdict.includes('rejected')) return 'qw-badge qw-badge-risk';
    return 'qw-badge qw-badge-warn';
  }

  function paintFactors() {
    const items = poolData?.items || [];
    const ops = (poolData?.operators || []).join(', ');
    const vars = (poolData?.variables || []).join(', ');
    const modelOpts = '<option value="">内置种子模板（免模型）</option>' +
      profiles.map(p => `<option value="${esc(p.id)}">${esc(p.label || p.model)} · ${esc(p.model)}</option>`).join('');

    const rows = items.map(item => {
      const v = item.last_validation;
      const valText = v && v.ok
        ? `IC=${esc(v.rank_ic)} · ICIR=${esc(v.icir ?? '—')} · OOS=${esc(v.out_of_sample_ic)} · 多空差 ${v.top_bottom_spread_pct > 0 ? '+' : ''}${esc(v.top_bottom_spread_pct)}%`
        : esc(v?.verdict || '未验证');
      const ck = item.kind === 'single'
        ? `<input type="checkbox" data-fp-pick="${esc(item.code)}" ${selected.has(item.code) ? 'checked' : ''}>`
        : '';
      return `<tr>
        <td>${ck}</td>
        <td><strong>${esc(item.name)}</strong><br><small>${esc(item.code)}</small></td>
        <td><span class="qw-badge">${item.kind === 'composite' ? '组合因子' : '单因子'}</span></td>
        <td><code>${esc(item.expression)}</code></td>
        <td>${valText}</td>
        <td><span class="${badgeCls(v?.verdict)}">${esc(v?.verdict || '待验证')}</span></td>
        <td>
          <div class="qw-actions">
            <button type="button" class="outline" data-fp-eval="${esc(item.code)}">验证</button>
            <button type="button" class="outline" data-fp-del="${esc(item.code)}">删除</button>
          </div>
        </td>
      </tr>`;
    }).join('');

    const corrHtml = corrData?.matrix?.length
      ? `<div class="qw-scroll"><table class="qw-table"><thead><tr><th>因子</th>${corrData.factors.map(f => `<th>${esc(f.name)}</th>`).join('')}</tr></thead><tbody>${corrData.matrix.map((row, i) => `<tr><th>${esc(corrData.factors[i].name)}</th>${row.map((val, j) => `<td class="${i !== j && val !== null && Math.abs(val) >= 0.7 ? 'qw-badge-warn' : ''}">${val === null ? '—' : esc(val)}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`
      : '';

    return `<div class="qw-grid-2">
      <div class="qw-card">
        <h3>AI 因子挖掘</h3>
        <form class="qw-form-grid" data-fp-form="mine">
          <label class="qw-field">验证标的<input name="symbol" value="600519.SH" required></label>
          <label class="qw-field">预测周期<select name="horizon"><option value="3">3 日</option><option value="5" selected>5 日</option><option value="10">10 日</option><option value="20">20 日</option></select></label>
          <label class="qw-field">挖掘模型<select name="profile_id">${modelOpts}</select></label>
          <label class="qw-field qw-field-full">挖掘方向 / 研究假设<input name="prompt" placeholder="例如：围绕低波动防御、短期反转与放量突破挖掘候选因子"></label>
          <div class="qw-field-full qw-actions">
            <button type="submit" class="primary" ${busy ? 'disabled' : ''}>AI 挖掘并验证</button>
            <button type="button" class="outline" data-fp-refresh>刷新因子池</button>
          </div>
        </form>
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </div>
      <div class="qw-card">
        <h3>新增单因子</h3>
        <form class="qw-form-grid" data-fp-form="single">
          <label class="qw-field">编码<input name="code" placeholder="my_rsi_rev" required></label>
          <label class="qw-field">名称<input name="name" placeholder="RSI 均值回归" required></label>
          <label class="qw-field">类别<input name="category" value="动量/反转"></label>
          <label class="qw-field">方向<select name="direction"><option value="1">正向 +1</option><option value="-1">反向 -1</option></select></label>
          <label class="qw-field qw-field-full">表达式<input name="expression" placeholder="zscore(roc(close, 10), 40)" required></label>
          <label class="qw-field qw-field-full">假设说明<input name="hypothesis" placeholder="短期极端偏离均值后回归"></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="primary" ${busy ? 'disabled' : ''}>保存并验证</button></div>
        </form>
        <small>算子：${esc(ops || '—')} · 变量：${esc(vars || '—')}</small>
      </div>
    </div>
    <div class="qw-card">
      <div class="qw-card-head">
        <h3>因子池（单因子 &amp; 组合因子）</h3>
        <div class="qw-actions">
          <input id="fp-combo-name" placeholder="组合因子名称" class="qw-field">
          <select id="fp-combo-mode" class="qw-field"><option value="equal">等权合成</option><option value="ic">IC 加权</option></select>
          <button type="button" class="outline" data-fp-combo>合成组合因子</button>
          <button type="button" class="outline" data-fp-corr>相关性矩阵</button>
        </div>
      </div>
      <div class="qw-scroll"><table class="qw-table"><thead><tr><th></th><th>因子</th><th>类型</th><th>表达式</th><th>最新验证指标</th><th>结论</th><th>操作</th></tr></thead><tbody>${rows || '<tr><td colspan="7">暂无因子，点击上方 AI 挖掘并验证</td></tr>'}</tbody></table></div>
      ${corrHtml}
    </div>`;
  }

  function paintCryptoEvo() {
    const wh = intelData?.warehouse || {};
    const intel = intelData?.intel || {};
    const fng = intel.fng?.latest;
    const stable = intel.flows?.stablecoins;
    const etfDays = intel.flows?.btc_etf?.days || [];
    const lastEtf = etfDays.length ? etfDays[etfDays.length - 1] : null;
    const fees = intel.onchain?.fees || {};
    const cross = intel.cross?.venues || {};
    const firstVenue = Object.entries(cross)[0];

    const kpis = [
      { l: '恐慌与贪婪', v: fng ? `${fng.value} (${fng.label})` : '—', s: `7日均 ${intel.fng?.avg7 ?? '—'}` },
      { l: '稳定币流通量', v: stable?.ok ? `$${stable.total_usd_b}B` : '—', s: stable?.top?.[0] ? `${stable.top[0].symbol} $${stable.top[0].usd_b}B` : 'DefiLlama' },
      { l: 'BTC ETF 净流入', v: lastEtf ? `${lastEtf.total_musd > 0 ? '+' : ''}${lastEtf.total_musd}M` : '—', s: lastEtf?.date || 'Farside' },
      { l: '链上推荐费率', v: fees.fastestFee ? `${fees.fastestFee} sat/vB` : '—', s: `经济 ${fees.economyFee ?? '—'} sat/vB` },
      { l: '跨所价差', v: firstVenue ? `${firstVenue[0]} ${firstVenue[1].premium_bps ?? '—'} bps` : '—', s: `工具数 ${intelData?.tools_count ?? 39}` },
    ].map(k => `<div class="qw-kpi"><small>${esc(k.l)}</small><strong>${esc(k.v)}</strong><small>${esc(k.s)}</small></div>`).join('');

    const cands = evoData?.candidates || [];
    const gears = evoData?.gears || {};
    const provenOpts = '<option value="pause">暂停（不交易）</option>' +
      cands.filter(c => c.status === 'proven').map(c => `<option value="${esc(c.key)}">${esc(c.key)} (OOS ${esc(c.oos_pnl_pct)}%)</option>`).join('');

    const candRows = cands.map(c => `<tr>
      <td><strong>${esc(c.key)}</strong></td>
      <td>${esc(c.bar)}</td>
      <td><span class="${badgeCls(c.status)}">${esc(c.status)}</span></td>
      <td>${esc(c.is_pnl_pct ?? '—')}%</td>
      <td>${esc(c.oos_pnl_pct ?? '—')}%</td>
      <td>${esc(c.shadow_pnl_pct ?? '—')}%</td>
      <td>${esc(c.note || '')}</td>
    </tr>`).join('');

    const tools = Object.entries(intelData?.tools || {});
    const toolOpts = tools.map(([k, v]) => `<option value="${esc(k)}">${esc(k)} · ${esc(v)}</option>`).join('');

    return `<div class="qw-kpi-strip">${kpis}</div>
    <div class="qw-grid-2">
      <div class="qw-card">
        <div class="qw-card-head">
          <h3>本地情报仓与周期采集</h3>
          <div class="qw-actions">
            <button type="button" class="outline" data-evo-act="collect">采集行情快照</button>
            <button type="button" class="primary" data-evo-act="run_cycle">执行一轮进化校验</button>
          </div>
        </div>
        <small>仓库覆盖：15m ${wh.candle_counts?.['15m'] ?? 0} · 1H ${wh.candle_counts?.['1H'] ?? 0} · 4H ${wh.candle_counts?.['4H'] ?? 0} · 1D ${wh.candle_counts?.['1D'] ?? 0} · 费率 ${wh.funding_rows ?? 0} · 快照 ${wh.snapshot_rows ?? 0}</small>
        <form class="qw-form-grid" data-fp-form="tool">
          <label class="qw-field qw-field-full">调用 BTC 情报工具（39 个）<select name="tool">${toolOpts}</select></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="outline">查询工具</button></div>
        </form>
        ${toolResult ? `<pre class="qw-scroll">${esc(JSON.stringify(toolResult, null, 2).slice(0, 1200))}</pre>` : ''}
        <p class="qw-status" role="status">${esc(statusText)}</p>
      </div>
      <div class="qw-card">
        <h3>提案入池与主策略档位</h3>
        <form class="qw-form-grid" data-fp-form="propose">
          <label class="qw-field">策略名<input name="name" value="ma_cross" required></label>
          <label class="qw-field">方向<select name="side"><option value="both">双向</option><option value="long">仅多</option><option value="short">仅空</option></select></label>
          <label class="qw-field">周期<select name="bar"><option value="1H" selected>1H</option><option value="4H">4H</option><option value="15m">15m</option><option value="1D">1D</option></select></label>
          <label class="qw-field">备注<input name="note" placeholder="提案依据"></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="primary">提交候选策略</button></div>
        </form>
        <form class="qw-form-grid" data-fp-form="gear">
          <label class="qw-field">环境<select name="scope"><option value="demo">模拟盘</option><option value="live">实盘</option></select></label>
          <label class="qw-field">已验证主策略<select name="selected_key">${provenOpts}</select></label>
          <div class="qw-field-full qw-actions"><button type="submit" class="outline">切换档位</button></div>
        </form>
        <small>当前模拟盘：${esc(gears.demo?.selected_key || 'pause')} · 当前实盘：${esc(gears.live?.selected_key || 'pause')}</small>
      </div>
    </div>
    <div class="qw-card">
      <h3>候选策略进化池（60/20/20 门控 + 前向影子 + 邻域稳健性）</h3>
      <div class="qw-scroll"><table class="qw-table"><thead><tr><th>策略</th><th>周期</th><th>状态</th><th>样本内</th><th>样本外</th><th>影子累计</th><th>说明</th></tr></thead><tbody>${candRows || '<tr><td colspan="7">暂无候选，先点击「采集行情快照」再「执行一轮进化校验」</td></tr>'}</tbody></table></div>
    </div>`;
  }

  function paint() {
    body.innerHTML = `<section class="qw-shell" data-factor-pool>
      <header class="qw-head">
        <div><p class="eyebrow">价格之外</p><h1 id="page-title">因子与策略池</h1></div>
        <div class="qw-tabs" role="group" aria-label="策略池切换">
          <button type="button" data-fp-tab="factors" aria-pressed="${tab === 'factors'}">A 股 AI 因子池</button>
          <button type="button" data-fp-tab="crypto" aria-pressed="${tab === 'crypto'}">BTC 策略进化池与情报仓</button>
        </div>
      </header>
      ${tab === 'factors' ? paintFactors() : paintCryptoEvo()}
    </section>`;
  }

  async function refresh() {
    try {
      const [fp, m, intel, evo] = await Promise.all([
        api('/api/v1/factors'),
        api('/api/v1/models/settings').catch(() => ({ profiles: [] })),
        api('/api/v1/crypto/intel').catch(() => null),
        api('/api/v1/crypto/evolution').catch(() => null),
      ]);
      poolData = fp;
      profiles = (m?.profiles || []).filter(p => p.key_configured === true || p.credential === 'none');
      if (intel?.ok) intelData = intel;
      if (evo?.ok) evoData = evo;
    } catch (e) {
      statusText = e.message;
    }
    paint();
  }

  async function draw() {
    paint();
    await refresh();
  }

  body.addEventListener('change', e => {
    const ck = e.target.closest('[data-fp-pick]');
    if (!ck) return;
    if (ck.checked) selected.add(ck.dataset.fpPick);
    else selected.delete(ck.dataset.fpPick);
  });

  body.addEventListener('click', async e => {
    const root = body.querySelector('[data-factor-pool]');
    if (!root || busy) return;
    const tBtn = e.target.closest('[data-fp-tab]');
    if (tBtn) { tab = tBtn.dataset.fpTab; statusText = ''; paint(); return; }
    if (e.target.closest('[data-fp-refresh]')) { await refresh(); return; }

    const evBtn = e.target.closest('[data-fp-eval]');
    if (evBtn) {
      busy = true; statusText = `正在验证因子 ${evBtn.dataset.fpEval}…`; paint();
      try {
        const rep = await api('/api/v1/factors', { action: 'evaluate', code: evBtn.dataset.fpEval, symbol: '600519.SH', horizon: 5 });
        statusText = `验证完成：Rank IC=${rep.rank_ic ?? '—'} · OOS=${rep.out_of_sample_ic ?? '—'} · ${rep.verdict || ''}`;
        await refresh();
      } catch (err) { statusText = err.message; paint(); }
      finally { busy = false; }
      return;
    }

    const delBtn = e.target.closest('[data-fp-del]');
    if (delBtn) {
      busy = true;
      try {
        await api('/api/v1/factors', { action: 'delete', code: delBtn.dataset.fpDel });
        selected.delete(delBtn.dataset.fpDel);
        statusText = `已删除因子 ${delBtn.dataset.fpDel}`;
        await refresh();
      } catch (err) { statusText = err.message; paint(); }
      finally { busy = false; }
      return;
    }

    if (e.target.closest('[data-fp-combo]')) {
      if (selected.size < 2) { statusText = '请先勾选至少 2 个单因子'; paint(); return; }
      busy = true; statusText = '正在合成组合因子…'; paint();
      try {
        const name = body.querySelector('#fp-combo-name')?.value?.trim() || '自定义组合因子';
        const weightMode = body.querySelector('#fp-combo-mode')?.value || 'equal';
        await api('/api/v1/factors', { action: 'composite', name, weight_mode: weightMode, components: [...selected].map(code => ({ code, weight: 1 })), symbol: '600519.SH', horizon: 5 });
        statusText = `组合因子「${name}」已入池`;
        await refresh();
      } catch (err) { statusText = err.message; paint(); }
      finally { busy = false; }
      return;
    }

    if (e.target.closest('[data-fp-corr]')) {
      const list = selected.size >= 2 ? [...selected] : (poolData?.items || []).filter(x => x.kind === 'single').slice(0, 4).map(x => x.code);
      if (list.length < 2) { statusText = '至少需要 2 个因子才能计算相关性'; paint(); return; }
      busy = true; statusText = '正在计算相关性矩阵…'; paint();
      try {
        corrData = await api('/api/v1/factors', { action: 'correlation', codes: list, symbol: '600519.SH' });
        statusText = '相关性矩阵已更新';
      } catch (err) { statusText = err.message; }
      finally { busy = false; paint(); }
      return;
    }

    const evoBtn = e.target.closest('[data-evo-act]');
    if (evoBtn) {
      busy = true;
      const act = evoBtn.dataset.evoAct;
      statusText = act === 'collect' ? '正在采集 OKX/链上/情绪快照…' : '正在执行进化校验…'; paint();
      try {
        const url = act === 'collect' ? '/api/v1/crypto/intel' : '/api/v1/crypto/evolution';
        const payload = act === 'collect' ? { action: 'collect' } : { action: 'run_cycle' };
        const res = await api(url, payload);
        statusText = res?.ok ? `完成：${act}` : (res?.error || '未完成');
        await refresh();
      } catch (err) { statusText = err.message; paint(); }
      finally { busy = false; }
    }
  });

  body.addEventListener('submit', async e => {
    const f = e.target.closest('[data-fp-form]');
    if (!f || busy) return;
    e.preventDefault();
    const fd = new FormData(f);
    busy = true;
    try {
      const kind = f.dataset.fpForm;
      if (kind === 'mine') {
        statusText = '正在 AI 挖掘并验证因子…'; paint();
        const res = await api('/api/v1/factors', {
          action: 'mine', prompt: String(fd.get('prompt') || ''),
          symbol: String(fd.get('symbol') || '600519.SH').trim().toUpperCase(),
          horizon: Number(fd.get('horizon') || 5),
          profile_id: fd.get('profile_id') || null,
        });
        statusText = `挖掘完成：${(res.mined || []).filter(x => x.accepted).length} 个候选已入池`;
        await refresh();
      } else if (kind === 'single') {
        const saved = await api('/api/v1/factors', {
          action: 'single', code: fd.get('code'), name: fd.get('name'),
          category: fd.get('category'), direction: Number(fd.get('direction') || 1),
          expression: fd.get('expression'), hypothesis: fd.get('hypothesis'),
        });
        statusText = `已保存因子：${saved.name || fd.get('name')}`;
        await refresh();
      } else if (kind === 'propose') {
        const res = await api('/api/v1/crypto/evolution', {
          action: 'propose', name: fd.get('name'), side: fd.get('side'),
          bar: fd.get('bar'), note: fd.get('note'),
        });
        statusText = res?.ok ? '候选策略已提交进化池' : (res?.error || '提交失败');
        await refresh();
      } else if (kind === 'gear') {
        const res = await api('/api/v1/crypto/evolution', {
          action: 'select_gear', scope: fd.get('scope'), selected_key: fd.get('selected_key'),
        });
        statusText = res?.ok ? `已切换 ${fd.get('scope')} 主策略为 ${fd.get('selected_key')}` : (res?.error || '切换失败');
        await refresh();
      } else if (kind === 'tool') {
        toolResult = await api('/api/v1/crypto/intel', { action: 'tool', tool: fd.get('tool') });
        statusText = toolResult?.ok ? `已调用工具：${fd.get('tool')}` : (toolResult?.error || '调用失败');
        paint();
      }
    } catch (err) { statusText = err.message; paint(); }
    finally { busy = false; }
  });

  return { draw };
};

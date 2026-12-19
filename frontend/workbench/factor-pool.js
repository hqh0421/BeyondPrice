'use strict';
window.MakeFactorPool = (function () {
  const t = (zh, en) => (window.BPDisplay ? window.BPDisplay.tr(zh, en) : zh);
  const el = (tag, text, cls) => {
    const n = document.createElement(tag);
    if (text != null) n.textContent = String(text);
    if (cls) n.className = cls;
    return n;
  };
  const btn = (text, cls = 'outline') => {
    const b = el('button', text, cls);
    b.type = 'button';
    return b;
  };

  async function api(path, body) {
    const init = { mode: 'same-origin', credentials: 'same-origin', cache: 'no-store', redirect: 'error' };
    if (body !== undefined) {
      Object.assign(init, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    }
    const r = await fetch('/api/v1/' + path, init);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data?.error?.message || data?.message || '操作失败');
    return data;
  }

  function badgeClass(verdict) {
    if (!verdict) return 'bp-fp-badge';
    if (verdict.includes('有效候选')) return 'bp-fp-badge bp-fp-badge-good';
    if (verdict.includes('过拟合') || verdict.includes('反向')) return 'bp-fp-badge bp-fp-badge-bad';
    if (verdict.includes('弱有效')) return 'bp-fp-badge bp-fp-badge-warn';
    return 'bp-fp-badge';
  }

  function mount(host) {
    const wrap = el('div', null, 'bp-fp-wrap');
    const selected = new Set();
    let poolItems = [];
    let operators = [];
    let profiles = [];
    let busy = false;

    const statusLine = el('p', '', 'sub');
    statusLine.setAttribute('role', 'status');

    // --- Top row: AI Mining + Manual Add side by side (horizontal desktop layout) ---
    const topRow = el('div', null, 'bp-fp-top');

    // --- 1. AI Mining Card ---
    const mineCard = el('section', null, 'pro-card bp-fp-card');
    mineCard.append(
      el('h2', t('AI 因子挖掘', 'AI Factor Mining')),
      el('p', t('输入研究主题，AI 生成假设与表达式并立即在真实历史日线上做 Rank IC / ICIR / 样本外验证后入池。', 'Describe a theme to generate, validate, and store candidate factors on real daily history.'), 'sub')
    );
    const mineGrid = el('div', null, 'bp-fp-inline-grid');
    const symWrap = el('label', t('验证标的', 'Symbol'), 'bp-fp-field');
    const symInput = document.createElement('input'); symInput.value = '600000.SH'; symInput.placeholder = '600000.SH';
    symWrap.append(symInput);

    const horWrap = el('label', t('周期', 'Horizon'), 'bp-fp-field');
    const horSelect = document.createElement('select');
    for (const d of [3, 5, 10, 20]) horSelect.append(new Option(d + t(' 日', 'd'), String(d)));
    horSelect.value = '5';
    horWrap.append(horSelect);

    const modelWrap = el('label', t('挖掘模型', 'Model'), 'bp-fp-field');
    const modelSelect = document.createElement('select');
    modelSelect.append(new Option(t('内置模板（免模型）', 'Built-in templates'), ''));
    modelWrap.append(modelSelect);
    mineGrid.append(symWrap, horWrap, modelWrap);

    const promptWrap = el('label', t('挖掘方向 / 研究假设', 'Research theme'), 'bp-fp-field');
    promptWrap.style.marginTop = '8px';
    const promptInput = document.createElement('textarea');
    promptInput.rows = 2;
    promptInput.placeholder = t('例如：围绕低波动防御、短期反转与放量突破挖掘 3 个低相关候选因子', 'e.g. Mine 3 low-correlation factors for low volatility, reversal, and volume breakout');
    promptWrap.append(promptInput);

    const mineActions = el('div', null, 'bp-fp-actions');
    const mineBtn = btn(t('AI 挖掘并验证', 'Mine & Validate'), 'primary');
    const refreshBtn = btn(t('刷新', 'Refresh'));
    mineActions.append(mineBtn, refreshBtn, statusLine);
    mineCard.append(mineGrid, promptWrap, mineActions);

    // --- 2. Manual Add Single Factor (side-by-side right card) ---
    const addDetails = el('section', null, 'pro-card bp-fp-card');
    addDetails.append(
      el('h2', t('新增单因子', 'Add Single Factor')),
      el('p', t('自定义安全公式表达式，保存后立即回测并入池。', 'Define a custom formula, validate immediately, and add to the pool.'), 'sub')
    );
    const addGrid = el('div', null, 'bp-fp-inline-grid-4');
    const mkField = (label, ph = '') => {
      const l = el('label', label, 'bp-fp-field');
      const i = document.createElement('input');
      i.placeholder = ph;
      l.append(i);
      return [l, i];
    };
    const [fCodeL, fCode] = mkField(t('编码', 'Code'), 'my_rsi_factor');
    const [fNameL, fName] = mkField(t('名称', 'Name'), 'RSI 均值回归');
    const [fCatL, fCat] = mkField(t('类别', 'Category'), '动量/反转');
    const dirWrap = el('label', t('方向', 'Direction'), 'bp-fp-field');
    const fDir = document.createElement('select');
    fDir.append(new Option(t('正向 +1', '+1'), '1'), new Option(t('反向 -1', '-1'), '-1'));
    dirWrap.append(fDir);
    addGrid.append(fCodeL, fNameL, fCatL, dirWrap);
    const exprRow = el('div', null, 'bp-fp-inline-grid-2');
    const [fExprL, fExpr] = mkField(t('表达式', 'Expression'), 'zscore(roc(close, 10), 40)');
    const [fHypL, fHyp] = mkField(t('假设说明', 'Hypothesis'), '短期极端偏离均值后回归');
    exprRow.append(fExprL, fHypL);
    const opHelp = el('p', '', 'sub bp-fp-ophelp');
    const addBtn = btn(t('保存并验证', 'Save & Validate'), 'primary');
    const addBar = el('div', null, 'bp-fp-actions'); addBar.append(addBtn);
    addDetails.append(addGrid, exprRow, opHelp, addBar);

    topRow.append(mineCard, addDetails);

    // --- 3. Factor Pool Table Card (full width, single-row header toolbar) ---
    const poolCard = el('section', null, 'pro-card bp-fp-card');
    const poolHead = el('div', null, 'bp-fp-headbar');
    const poolTitleWrap = el('div');
    poolTitleWrap.append(
      el('h2', t('因子池（单因子 & 组合因子）', 'Factor Pool (Single & Composite)')),
      el('p', t('勾选 2 个以上单因子，可合成标准化组合因子并查看相关性矩阵（|r| ≥ 0.7 自动标黄）。', 'Select 2+ single factors to synthesize a composite and inspect correlations.'), 'sub')
    );

    const comboBar = el('div', null, 'bp-fp-toolbar');
    const comboName = document.createElement('input');
    comboName.placeholder = t('新组合因子名称', 'Composite name');
    comboName.className = 'bp-fp-compact-input';
    const weightMode = document.createElement('select');
    weightMode.className = 'bp-fp-compact-input';
    weightMode.append(
      new Option(t('等权合成', 'Equal weight'), 'equal'),
      new Option(t('IC 加权合成', 'IC-weighted'), 'ic')
    );
    const buildComboBtn = btn(t('合成组合因子并验证', 'Build Composite'));
    const corrBtn = btn(t('相关性矩阵', 'Correlations'));
    comboBar.append(comboName, weightMode, buildComboBtn, corrBtn);
    poolHead.append(poolTitleWrap, comboBar);

    const tableHolder = el('div', null, 'official-table');
    const corrHolder = el('div', null, 'bp-fp-corr-wrap');
    poolCard.append(poolHead, tableHolder, corrHolder);

    wrap.append(topRow, poolCard);
    host.append(wrap);

    function setMsg(text, isErr = false) {
      statusLine.textContent = text;
      statusLine.style.color = isErr ? '#b71c1c' : '';
    }

    function setBusy(v) {
      busy = v;
      for (const b of [mineBtn, refreshBtn, buildComboBtn, corrBtn, addBtn]) b.disabled = v;
    }

    function renderPool() {
      const tbl = el('table', null, 'bp-fp-table');
      const thead = el('thead'), hr = el('tr');
      for (const col of ['', t('因子 / 编码', 'Factor'), t('类型', 'Type'), t('表达式 / 组成', 'Expression'), t('最新验证指标（Rank IC / ICIR / OOS / 多空差）', 'Validation'), t('结论', 'Verdict'), t('操作', 'Actions')]) {
        hr.append(el('th', col));
      }
      thead.append(hr); tbl.append(thead);
      const tbody = el('tbody');
      for (const item of poolItems) {
        const tr = el('tr');
        const tdCk = el('td');
        if (item.kind === 'single') {
          const ck = document.createElement('input');
          ck.type = 'checkbox';
          ck.checked = selected.has(item.code);
          ck.onchange = () => { if (ck.checked) selected.add(item.code); else selected.delete(item.code); };
          tdCk.append(ck);
        }
        const tdName = el('td');
        tdName.append(el('strong', item.name), el('div', item.code, 'bp-fp-code'));
        if (item.hypothesis) tdName.append(el('small', item.hypothesis, 'sub'));

        const tdType = el('td');
        tdType.append(el('span', item.kind === 'composite' ? t('组合因子', 'Composite') : t('单因子', 'Single'), 'bp-fp-badge'));
        if (item.origin === 'ai') tdType.append(el('span', 'AI', 'bp-fp-badge bp-fp-badge-good'));
        else if (item.origin === 'ai_seed') tdType.append(el('span', t('模板', 'Seed'), 'bp-fp-badge'));

        const tdExpr = el('td');
        tdExpr.append(el('div', item.expression, 'bp-fp-code'));

        const tdVal = el('td');
        const v = item.last_validation;
        if (v && v.ok) {
          tdVal.append(
            el('div', `IC=${v.rank_ic} · ICIR=${v.icir ?? '—'} · OOS=${v.out_of_sample_ic}`),
            el('small', `${t('多空差', 'Spread')} ${v.top_bottom_spread_pct > 0 ? '+' : ''}${v.top_bottom_spread_pct}% · ${t('胜率', 'Win')} ${v.hit_rate_pct}% · ${v.symbol} (${v.horizon}d, n=${v.samples})`, 'sub')
          );
        } else {
          tdVal.append(el('small', v?.verdict || t('尚未验证，点右侧「验证」', 'Not validated yet'), 'sub'));
        }

        const tdVerd = el('td');
        tdVerd.append(el('span', v?.verdict || '—', badgeClass(v?.verdict)));

        const tdAct = el('td');
        const actWrap = el('div', null, 'bp-fp-actions'); actWrap.style.marginTop = '0';
        const valBtn = btn(t('验证', 'Validate'));
        valBtn.style.cssText = 'padding:3px 8px;font-size:.76rem;';
        valBtn.onclick = async () => {
          if (busy) return;
          setBusy(true); setMsg(t('正在真实历史日线上验证 ', 'Validating ') + item.name + '…');
          try {
            const rep = await api('factors/validate', { code: item.code, symbol: symInput.value.trim().toUpperCase(), horizon: Number(horSelect.value) });
            await loadPool();
            setMsg(`${item.name}: Rank IC=${rep.rank_ic ?? '—'} · OOS=${rep.out_of_sample_ic ?? '—'} · ${rep.verdict}`);
          } catch (e) { setMsg(e.message, true); }
          finally { setBusy(false); }
        };
        const delBtn = btn(t('删除', 'Delete'));
        delBtn.style.cssText = 'padding:3px 8px;font-size:.76rem;';
        delBtn.onclick = async () => {
          if (busy) return;
          setBusy(true);
          try {
            await api('factors/delete', { code: item.code });
            selected.delete(item.code);
            await loadPool();
            setMsg(t('已移除因子：', 'Removed: ') + item.code);
          } catch (e) { setMsg(e.message, true); }
          finally { setBusy(false); }
        };
        actWrap.append(valBtn, delBtn); tdAct.append(actWrap);
        tr.append(tdCk, tdName, tdType, tdExpr, tdVal, tdVerd, tdAct);
        tbody.append(tr);
      }
      tbl.append(tbody);
      tableHolder.replaceChildren(tbl);
    }

    function renderCorr(data) {
      if (!data?.matrix?.length) { corrHolder.replaceChildren(); return; }
      const box = el('div');
      box.append(el('h3', t('因子相关性矩阵（', 'Correlation Matrix (') + data.symbol + '）', 'bp-ap-title'));
      const tbl = el('table', null, 'bp-fp-table');
      const thead = el('thead'), hr = el('tr'); hr.append(el('th', ''));
      for (const f of data.factors) hr.append(el('th', f.name));
      thead.append(hr); tbl.append(thead);
      const tbody = el('tbody');
      data.matrix.forEach((row, i) => {
        const tr = el('tr');
        tr.append(el('th', data.factors[i].name));
        row.forEach((v, j) => {
          const td = el('td', v === null ? '—' : String(v));
          if (i !== j && v !== null && Math.abs(v) >= 0.7) td.className = 'bp-fp-corr-high';
          tr.append(td);
        });
        tbody.append(tr);
      });
      tbl.append(tbody); box.append(tbl);
      if (data.high_correlation_pairs?.length) {
        box.append(el('p', t('注意：存在高相关因子对（|r| ≥ 0.7），组合时避免重复加权。', 'Warning: high correlation pairs detected (|r| >= 0.7).'), 'official-warn'));
      }
      corrHolder.replaceChildren(box);
    }

    async function loadPool() {
      const data = await api('factors');
      poolItems = data.items || [];
      operators = data.operators || [];
      opHelp.textContent = t('可用算子：', 'Operators: ') + operators.join(', ') + t(' · 变量：', ' · Vars: ') + (data.variables || []).join(', ');
      renderPool();
    }

    async function loadModels() {
      try {
        const m = await api('models/settings');
        profiles = (m.profiles || []).filter(p => p.key_configured === true || p.credential === 'none');
        modelSelect.replaceChildren(new Option(t('内置种子模板（免模型）', 'Built-in templates (no LLM)'), ''));
        for (const p of profiles) modelSelect.append(new Option((p.label || p.model) + ' · ' + p.model, p.id));
        if (m.default_id && profiles.some(p => p.id === m.default_id)) modelSelect.value = m.default_id;
      } catch { /* fallback to templates */ }
    }

    mineBtn.onclick = async () => {
      if (busy) return;
      setBusy(true); setMsg(t('正在挖掘候选因子并在真实历史日线上验证…', 'Mining and validating factors on real history…'));
      try {
        const res = await api('factors/mine', {
          prompt: promptInput.value.trim(),
          symbol: symInput.value.trim().toUpperCase(),
          profile_id: modelSelect.value || null,
          horizon: Number(horSelect.value),
        });
        poolItems = res.pool || [];
        renderPool();
        const okCount = (res.mined || []).filter(x => x.accepted).length;
        setMsg(`${res.mode === 'ai_llm' ? t('AI 模型挖掘完成', 'AI mining done') : t('模板挖掘完成', 'Seed mining done')}：${okCount} ${t('个候选因子已实测并入池。', 'factors validated and added.')}`);
      } catch (e) { setMsg(e.message, true); }
      finally { setBusy(false); }
    };

    refreshBtn.onclick = async () => {
      if (busy) return;
      setBusy(true);
      try { await loadPool(); await loadModels(); setMsg(t('已刷新因子池。', 'Pool refreshed.')); }
      catch (e) { setMsg(e.message, true); }
      finally { setBusy(false); }
    };

    buildComboBtn.onclick = async () => {
      if (busy) return;
      if (selected.size < 2) { setMsg(t('请先勾选至少 2 个单因子。', 'Select at least 2 single factors.'), true); return; }
      setBusy(true); setMsg(t('正在合成组合因子并跑样本外验证…', 'Building & validating composite factor…'));
      try {
        const res = await api('factors/composite', {
          name: comboName.value.trim() || t('自定义组合因子', 'Custom Composite'),
          weight_mode: weightMode.value,
          components: [...selected].map(code => ({ code, weight: 1 })),
          symbol: symInput.value.trim().toUpperCase(),
          horizon: Number(horSelect.value),
        });
        await loadPool();
        const v = res.validation;
        setMsg(t('组合因子已入池：', 'Composite created: ') + (v?.ok ? `Rank IC=${v.rank_ic} · OOS=${v.out_of_sample_ic} · ${v.verdict}` : t('已保存', 'saved')));
      } catch (e) { setMsg(e.message, true); }
      finally { setBusy(false); }
    };

    corrBtn.onclick = async () => {
      if (busy) return;
      const list = selected.size >= 2 ? [...selected] : poolItems.filter(x => x.kind === 'single').slice(0, 4).map(x => x.code);
      if (list.length < 2) { setMsg(t('至少需要 2 个因子才能算相关性。', 'Need at least 2 factors.'), true); return; }
      setBusy(true); setMsg(t('正在计算因子相关性矩阵…', 'Computing correlation matrix…'));
      try {
        const data = await api('factors/correlate', { codes: list, symbol: symInput.value.trim().toUpperCase() });
        renderCorr(data);
        setMsg(t('相关性矩阵已更新。', 'Correlation matrix updated.'));
      } catch (e) { setMsg(e.message, true); }
      finally { setBusy(false); }
    };

    addBtn.onclick = async () => {
      if (busy) return;
      setBusy(true);
      try {
        const saved = await api('factors', {
          code: fCode.value.trim(), name: fName.value.trim(), category: fCat.value.trim(),
          direction: Number(fDir.value), expression: fExpr.value.trim(), hypothesis: fHyp.value.trim(),
        });
        await api('factors/validate', { code: saved.code, symbol: symInput.value.trim().toUpperCase(), horizon: Number(horSelect.value) });
        await loadPool();
        setMsg(t('已保存并验证因子：', 'Saved & validated: ') + saved.name);
      } catch (e) { setMsg(e.message, true); }
      finally { setBusy(false); }
    };

    void loadPool().catch(e => setMsg(e.message, true));
    void loadModels();
  }

  return { mount };
})();

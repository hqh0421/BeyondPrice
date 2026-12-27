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
    if (!r.ok) throw Object.assign(new Error('factor_request'),{status:r.status,code:data?.error?.code??data?.code});
    return data;
  }

  function safeError(e){
    const reasons={
      FACTOR_HISTORY_DISABLED:t('验证需要授权并启用 A 股公开历史行情，请检查行情来源。','Validation requires authorized public A-share history. Check Data sources.'),
      FACTOR_SYMBOL_INVALID:t('请输入有效的 A 股代码，如 600000.SH。','Enter an A-share ticker such as 600000.SH.'),
      FACTOR_INSUFFICIENT_HISTORY:t('可用日线不足 60 个交易日，请更换标的。','Fewer than 60 trading days are available. Choose another instrument.'),
      FACTOR_HISTORY_INVALID:t('无法核实历史行情，请检查数据来源。','Could not verify historical prices. Check Data sources.'),
      FACTOR_DUPLICATE:t('因子编码已存在，请更换编码。','This factor code is already in use. Choose another code.'),
      FACTOR_IN_USE:t('请先移除使用该因子的组合。','Remove composites that use this factor first.')
    };
    if(Object.hasOwn(reasons,e?.code))return reasons[e.code];
    return ({400:t('请检查输入内容。','Check the input.'),403:t('当前操作未获授权。','This action is not authorized.'),404:t('未找到对应因子或资料。','Factor or data was not found.'),409:t('记录已有变更，请刷新后再试。','The record changed. Refresh and try again.'),422:t('输入无效或缺少必要资料。','Invalid input or required data is missing.'),429:t('请求过于频繁，请稍后再试。','Too many requests. Try again later.'),503:t('所需行情或服务暂不可用，请检查数据源。','Market data or service is unavailable. Check data sources.')})[e?.status]||t('操作暂未完成，请稍后再试。','The action did not complete. Try again later.');
  }
  function verdictText(v){
    return ({'样本不足':t('样本不足','Insufficient sample'),'证据不足':t('证据不足','Insufficient evidence'),'反向因子（可反转方向）':t('反向因子（可反转方向）','Inverse factor (direction may be reversed)'),'样本外衰减（疑似过拟合）':t('样本外衰减（疑似过拟合）','Out-of-sample decay (possible overfit)'),'有效候选':t('有效候选','Promising candidate'),'弱有效':t('弱有效','Weak signal'),'无明显区分度':t('无明显区分度','No clear distinction')})[v]||(v?t('暂无可核对结论','Conclusion unavailable'):'—');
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
    let busy = false;

    const statusLine = el('p', '', 'sub');
    statusLine.setAttribute('role', 'status');

    // --- Top row: Template validation + Manual Add side by side (horizontal desktop layout) ---
    const topRow = el('div', null, 'bp-fp-top');

    // --- 1. Template validation Card ---
    const mineCard = el('section', null, 'pro-card bp-fp-card');
    mineCard.append(
      el('h2', t('内置因子模板', 'Factor templates')),
      el('p', t('验证需授权并启用 A 股公开历史行情，使用最多 240 个交易日的不复权数据，不调用付费模型。', 'Validation requires authorized public A-share history. It uses up to 240 unadjusted daily bars without calling a paid model.'), 'sub'),
      el('p', t('历史相关性和分组差异不代表策略收益。未计费用、分红送转和滑点。', 'Historical correlations and group spreads do not represent strategy returns. Fees, corporate actions and slippage are excluded.'), 'sub')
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

    mineGrid.append(symWrap, horWrap);

    const mineActions = el('div', null, 'bp-fp-actions');
    const mineBtn = btn(t('验证并导入模板', 'Validate templates'), 'primary');
    const refreshBtn = btn(t('刷新', 'Refresh'));
    mineActions.append(mineBtn, refreshBtn, statusLine);
    mineCard.append(mineGrid, mineActions);

    // --- 2. Manual Add Single Factor (side-by-side right card) ---
    const addDetails = el('section', null, 'pro-card bp-fp-card');
    addDetails.append(
      el('h2', t('新增单因子', 'Add Single Factor')),
      el('p', t('先保存公式，再尝试验证。未开启公开备源时仍可保存。', 'Save a formula locally, then try validation when data is enabled.'), 'sub')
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
    const [fNameL, fName] = mkField(t('名称', 'Name'), t('RSI 均值回归','RSI mean reversion'));
    const [fCatL, fCat] = mkField(t('类别', 'Category'), t('动量/反转','Momentum/reversal'));
    const dirWrap = el('label', t('方向', 'Direction'), 'bp-fp-field');
    const fDir = document.createElement('select');
    fDir.append(new Option(t('正向 +1', '+1'), '1'), new Option(t('反向 -1', '-1'), '-1'));
    dirWrap.append(fDir);
    addGrid.append(fCodeL, fNameL, fCatL, dirWrap);
    const exprRow = el('div', null, 'bp-fp-inline-grid-2');
    const [fExprL, fExpr] = mkField(t('表达式', 'Expression'), 'zscore(roc(close, 10), 40)');
    const [fHypL, fHyp] = mkField(t('假设说明', 'Hypothesis'), t('短期极端偏离均值后回归','Mean reversion after a short-term extreme'));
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
      new Option(t('滚动标准化 · 等权', 'Rolling z-score · equal'), 'equal')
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
      for (const col of ['', t('因子 / 编码', 'Factor'), t('类型', 'Type'), t('表达式 / 组成', 'Expression'), t('最新验证指标（Rank IC / ICIR / OOS / 分组差）', 'Validation'), t('结论', 'Verdict'), t('操作', 'Actions')]) {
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
        if (v?.ok && v.top_bottom_spread_pct != null) {
          tdVal.append(
            el('div', `IC=${v.rank_ic} · ICIR=${v.icir ?? '—'} · OOS=${v.out_of_sample_ic}`),
            el('small', `${t('分组差', 'Spread')} ${v.top_bottom_spread_pct > 0 ? '+' : ''}${v.top_bottom_spread_pct}% · ${t('高分组上涨占比', 'Top group positive')} ${v.hit_rate_pct}% · ${v.symbol} (${v.horizon}d, n=${v.samples}) · ${v.source} · ${v.through}`, 'sub')
          );
        } else {
          tdVal.append(el('small', v?.verdict ? verdictText(v.verdict) : t('尚未验证','Not validated yet'), 'sub'));
        }

        const tdVerd = el('td');
        tdVerd.append(el('span', verdictText(v?.verdict), badgeClass(v?.verdict)));

        const tdAct = el('td');
        const actWrap = el('div', null, 'bp-fp-actions'); actWrap.style.marginTop = '0';
        const valBtn = btn(t('验证', 'Validate'));
        valBtn.style.cssText = 'padding:3px 8px;font-size:.76rem;';
        valBtn.onclick = async () => {
          if (busy) return;
          setBusy(true); setMsg(t('正在验证 ', 'Validating ') + item.name + '…');
          try {
            const rep = await api('factors/validate', { code: item.code, symbol: symInput.value.trim().toUpperCase(), horizon: Number(horSelect.value) });
            await loadPool();
            setMsg(`${item.name}: Rank IC=${rep.rank_ic ?? '—'} · OOS=${rep.out_of_sample_ic ?? '—'} · ${verdictText(rep.verdict)}`);
          } catch (e) { setMsg(safeError(e), true); }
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
          } catch (e) { setMsg(safeError(e), true); }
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

    mineBtn.onclick = async () => {
      if (busy) return;
      setBusy(true); setMsg(t('正在验证模板…', 'Validating templates…'));
      try {
        const res = await api('factors/mine', {
          symbol: symInput.value.trim().toUpperCase(),
          horizon: Number(horSelect.value),
        });
        poolItems = res.pool || [];
        renderPool();
        const okCount = (res.mined || []).filter(x => x.accepted).length;
        setMsg(t('已新增模板 ', 'Templates added: ') + okCount + t(' 个，已有编码不覆盖。', '. Existing codes are preserved.'));
      } catch (e) { setMsg(safeError(e), true); }
      finally { setBusy(false); }
    };

    refreshBtn.onclick = async () => {
      if (busy) return;
      setBusy(true);
      try { await loadPool(); setMsg(t('已刷新因子池。', 'Pool refreshed.')); }
      catch (e) { setMsg(safeError(e), true); }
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
        setMsg(t('组合因子已入池：', 'Composite created: ') + (v?.ok ? `Rank IC=${v.rank_ic} · OOS=${v.out_of_sample_ic} · ${verdictText(v.verdict)}` : v?.verdict ? verdictText(v.verdict) : t('已保存，未完成验证', 'Saved without validation')));
      } catch (e) { setMsg(safeError(e), true); }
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
      } catch (e) { setMsg(safeError(e), true); }
      finally { setBusy(false); }
    };

    addBtn.onclick = async () => {
      if (busy) return;
      setBusy(true);
      let saved;
      try {
        saved = await api('factors', {
          code: fCode.value.trim(), name: fName.value.trim(), category: fCat.value.trim(),
          direction: Number(fDir.value), expression: fExpr.value.trim(), hypothesis: fHyp.value.trim(),
        });
        await loadPool();
        const result = await api('factors/validate', { code: saved.code, symbol: symInput.value.trim().toUpperCase(), horizon: Number(horSelect.value) });
        await loadPool();
        setMsg(t('已保存 ', 'Saved ') + saved.name + ' · ' + verdictText(result.verdict));
      } catch (e) { setMsg((saved?t('因子已保存。','Factor saved. '):'')+safeError(e), true); }
      finally { setBusy(false); }
    };

    void loadPool().catch(e => setMsg(safeError(e), true));
  }

  return { mount };
})();

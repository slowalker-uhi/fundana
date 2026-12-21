/* Stage 6.38 生产验收：增强榜候选对比 + 单一动态业绩门研究视图 + 分榜视角。
   真实生产数据 1440/390；只读操作，不改 publication / screen_decision。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage638/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) {
  const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {}
  return j || { error: r.status() };
}
function chk(name, pass, detail) {
  checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 1600) });
}
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) {
  await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' });
  await p.waitForLoadState('networkidle').catch(() => {});
  await sleep(700);
}
async function downloadCsv(p, selector, filename) {
  const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 12000 }), p.click(selector)]);
  const abs = path.join(OUT, filename);
  await dl.saveAs(abs);
  return { path: abs, bytes: fs.statSync(abs).size, text: fs.readFileSync(abs, 'utf8').replace(/^\ufeff/, '') };
}
function csvLines(text) { return text.trim().split(/\r?\n/); }

(async () => {
  const browser = await chromium.launch({
    executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe',
    headless: true, args: ['--no-sandbox', '--disable-gpu']
  });
  const ctx = await browser.newContext({
    viewport: { width: 1440, height: 900 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai',
    acceptDownloads: true
  });
  const p = await ctx.newPage();
  const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz');
  const pub = await api(p, '/api/v1/publications/current');
  const stable = await api(p, '/api/v1/rankings/layers?board=bond_stable');
  const enhanced = await api(p, '/api/v1/rankings/layers?board=bond_enhanced');
  const runId = (pub.data && pub.data.run_id) || '';
  const reviewEnh = await api(p, '/api/v1/review/holdings?board=bond_enhanced&run_id=' +
    encodeURIComponent(runId) + '&limit=500');
  const reviewEnhCredit = await api(p, '/api/v1/review/holdings?board=bond_enhanced&run_id=' +
    encodeURIComponent(runId) + '&reason=credit_issuer&limit=500');
  const dynamic = await api(p, '/api/v1/research/enhanced_dynamic?run_id=' + encodeURIComponent(runId));
  const watchApi = await api(p, '/api/v1/rankings?board=bond_watch&limit=200');
  const lockedApi = await api(p, '/api/v1/rankings?board=bond_locked&limit=200');
  const rookieApi = await api(p, '/api/v1/rankings?board=bond_rookie&limit=200');
  const coreApi = await api(p, '/api/v1/rankings?board=bond_core&limit=50');
  const core10Api = await api(p, '/api/v1/rankings?board=bond_core10&limit=50');
  const longApi = await api(p, '/api/v1/rankings?board=bond_long&limit=50');
  const dec006207 = await api(p, '/api/v1/funds/006207/decision');
  const watchCsv = await p.request.get(BASE + '/api/v1/rankings?board=bond_watch&fmt=csv&view=full');
  const watchCsvText = (await watchCsv.text()).replace(/^\ufeff/, '');
  facts.health = health.data; facts.publication = pub.data;
  facts.stable = stable.data; facts.enhanced = enhanced.data;
  facts.review_enhanced = reviewEnh.data; facts.review_enhanced_credit = reviewEnhCredit.data;
  facts.dynamic = Object.assign({}, dynamic.data, {
    candidates: (dynamic.data && dynamic.data.candidates || []).slice(0, 24),
    candidates_truncated: ((dynamic.data && dynamic.data.candidates) || []).length,
  });
  facts.watch = watchApi.data; facts.locked = lockedApi.data; facts.rookie = rookieApi.data;
  facts.core = coreApi.data; facts.core10 = core10Api.data; facts.long = longApi.data;
  facts.decision_006207 = dec006207.data;

  chk('health_1_8_6', health.data && health.data.code_version === '1.8.6',
      health.data && { version: health.data.code_version, tables: health.data.tables });
  chk('publication_gen116', pub.data && pub.data.generation === 116 &&
      pub.data.run_id === '20261221T073840-screen-16f92e',
      pub.data && { generation: pub.data.generation, run_id: pub.data.run_id, boards: pub.data.boards });
  const sc = (stable.data || {}).counts || {}, ec = (enhanced.data || {}).counts || {};
  const ef = (enhanced.data || {}).funnel || {}, sf = (stable.data || {}).funnel || {};
  chk('enhanced_counts_2_formal_12_pending_families',
      ec.formal === 2 && ec.formal_families === 2 && ec.holdings_pending === 16 &&
      ec.holdings_pending_families === 12 && ec.research_candidates === 18 &&
      ec.research_families === 14 && ec.near_miss === 49 && ec.holdings_violation === 0,
      JSON.stringify(ec));
  chk('enhanced_funnel_2921_894_26_2',
      ef.universe === 2921 && ef.admission_reached === 894 && ef.admission_passed === 26 &&
      ef.qualified === 2 && ef.formal === 2, JSON.stringify(ef));
  chk('stable_counts_12_pending_91_violation_2_dedupe_4',
      sc.formal === 12 && sc.holdings_pending === 91 && sc.holdings_pending_families === 65 &&
      sc.holdings_violation === 2 && sc.dedupe_excluded === 4 && sc.near_miss === 480,
      JSON.stringify(sc));
  chk('review_enhanced_16_and_credit_15',
      reviewEnh.data && reviewEnh.data.total === 16 &&
      reviewEnhCredit.data && reviewEnhCredit.data.total === 15 &&
      reviewEnhCredit.data.total_before_reason === 16 &&
      reviewEnhCredit.data.items.every(x => (x.unknown_constraints || []).includes('credit_issuer')),
      { all: reviewEnh.data && reviewEnh.data.total, credit: reviewEnhCredit.data && reviewEnhCredit.data.total,
        combos: reviewEnhCredit.data && reviewEnhCredit.data.by_constraint });
  chk('decision_default_bound_to_publication',
      dec006207.data && dec006207.data.run_id === runId &&
      dec006207.data.holdings_eligibility && dec006207.data.holdings_eligibility.state === 'holdings_unknown',
      dec006207.data && { run_id: dec006207.data.run_id, state: (dec006207.data.holdings_eligibility || {}).state });
  const dd = (dynamic.data || {});
  const dc = dd.counts || {};
  chk('dynamic_research_only_counts',
      dd.research_only === true && dd.status === 'ok' && dd.strategy === 'enhanced_dynamic_v1' &&
      dc.investable_shares === 894 && dc.dynamic_passed_shares === 428 &&
      dc.dynamic_passed_families === 229 && dc.research_candidates === 6 &&
      dc.holdings_pending === 272 && dc.manager_blocked === 129 && dc.risk_blocked === 19 &&
      dc.holdings_violation === 0 && dc.family_folded === 2,
      JSON.stringify({ counts: dc, strategy: dd.strategy }));
  const dstyles = dd.styles || {};
  const drc = (dd.candidates || []).filter(x => x.stage === 'research_candidate');
  chk('dynamic_styles_thresholds_and_fee_evidence',
      Object.keys(dstyles).length === 3 &&
      Object.keys(dstyles).every(k => dstyles[k].status === 'ok' && dstyles[k].threshold != null &&
        dstyles[k].effective_families >= 30 && dstyles[k].median_net_return_pct != null) &&
      drc.length === 6 && drc.every(x => x.absolute_return_pct != null && x.net_return_pct != null &&
        x.excess_pct != null && x.threshold != null && x.fee_evidence && x.fee_evidence.cost_1y_pct != null),
      { styles: Object.keys(dstyles).map(k => [k, dstyles[k].effective_families, dstyles[k].threshold, dstyles[k].median_net_return_pct]),
        research: drc.map(x => x.fcode) });
  chk('watch_locked_rookie_holdings_summary',
      watchApi.meta && watchApi.meta.holdings_summary && watchApi.meta.holdings_summary.violation === 7 &&
      watchApi.meta.holdings_summary.unknown === 78 &&
      lockedApi.meta && lockedApi.meta.holdings_summary && lockedApi.meta.holdings_summary.unknown === 9 &&
      rookieApi.meta && rookieApi.meta.holdings_summary && rookieApi.meta.holdings_summary.no_conclusion === 30,
      { watch: watchApi.meta && watchApi.meta.holdings_summary, locked: lockedApi.meta && lockedApi.meta.holdings_summary,
        rookie: rookieApi.meta && rookieApi.meta.holdings_summary });
  chk('degenerate_boards_3_1_1_and_views',
      coreApi.meta && coreApi.meta.total === 3 && coreApi.meta.board_view &&
      coreApi.meta.board_view.view_mode === 'screen_view' &&
      core10Api.meta && core10Api.meta.total === 1 && core10Api.meta.board_view &&
      core10Api.meta.board_view.view_mode === 'portfolio_tool' &&
      longApi.meta && longApi.meta.total === 1 && longApi.meta.board_view &&
      longApi.meta.board_view.view_mode === 'screen_view',
      { core: coreApi.meta && [coreApi.meta.total, coreApi.meta.board_view],
        core10: core10Api.meta && [core10Api.meta.total, core10Api.meta.board_view],
        long: longApi.meta && [longApi.meta.total, longApi.meta.board_view] });
  chk('watch_csv_has_holdings_columns',
      watchCsvText.split(/\r?\n/)[0].includes('持仓证据结论') &&
      watchCsvText.split(/\r?\n/)[0].includes('已超限约束'),
      watchCsvText.split(/\r?\n/)[0].slice(0, 500));

  // ── 1440：增强榜默认研究候选对比 ─────────────────────────────
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 }).catch(() => {});
  await p.waitForSelector('#rank-layers [data-layer="dynamic"]', { timeout: 10000 }).catch(() => {});
  await sleep(500);
  const enhPage = await p.evaluate(() => ({
    layerButtons: Array.from(document.querySelectorAll('#rank-layers [data-layer]')).map(x => x.innerText.trim()),
    note: (document.getElementById('rank-layers') || {}).innerText || '',
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1800),
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    reasonOptions: Array.from(document.querySelectorAll('#lf-reason option')).map(x => x.innerText.trim()),
    filterOpen: (() => { const d = document.querySelector('details.layer-filter-details'); return d ? d.open : null; })(),
  }));
  facts.enhanced_page = enhPage;
  chk('ui_enhanced_research_18_rows_14_families',
      /研究候选（非正式推荐）\s*18 份额/.test(enhPage.body) &&
      /14 家族（正式 2 家族 \+ 待核 12 家族）/.test(enhPage.body) &&
      enhPage.rows === 18 && enhPage.reasonOptions.some(x => /单一信用发行人集中度（15）/.test(x)) &&
      enhPage.layerButtons.some(x => /动态研究/.test(x)),
      JSON.stringify({ rows: enhPage.rows, note: enhPage.note.slice(0, 200), opts: enhPage.reasonOptions.slice(0, 6) }));
  await shot(p, 'enhanced-research-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜默认研究候选对比（2 正式 + 12 待核家族）' });

  await p.selectOption('#lf-reason', 'unknown:credit_issuer');
  await p.click('#layer-filters button.primary');
  await p.waitForFunction(() => document.querySelectorAll('#rank-body .layer-table tbody tr').length === 15, null, { timeout: 10000 });
  const creditView = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1000),
    meta: (document.getElementById('rank-meta') || {}).innerText || '',
  }));
  facts.credit_filter_view = creditView;
  chk('ui_single_reason_credit_issuer_15_rows',
      creditView.rows === 15 && /持仓待核/.test(creditView.body) && /15 份额/.test(creditView.body),
      JSON.stringify({ rows: creditView.rows, meta: creditView.meta }));
  const csv1 = await downloadCsv(p, 'button:has-text("导出 CSV")', 'enhanced-research-credit-issuer.csv');
  const lines1 = csvLines(csv1.text);
  chk('ui_layer_export_matches_filter_15_rows',
      lines1.length === 16 && lines1[0].includes('缺证约束') && lines1[0].includes('同家族份额数') &&
      lines1.slice(1).every(x => x.includes('credit_issuer')),
      { bytes: csv1.bytes, lines: lines1.length, header: lines1[0].slice(0, 260) });
  await shot(p, 'enhanced-credit-filter-1440.png', { route: '#/rankings?board=bond_enhanced&reason=credit_issuer', viewport: '1440x900', scenario: '单项发行人集中度筛选命中 15 个份额（含其它缺项）' });

  // 证据弹窗 + 对比
  await p.locator('#rank-body .layer-table tbody tr button', { hasText: '证据' }).first().click();
  await p.waitForSelector('.modal[data-screening-evidence] .modal-head', { timeout: 9000 }).catch(() => {});
  await sleep(700);
  const modal = await p.evaluate(() => {
    const m = document.querySelector('.modal[data-screening-evidence]');
    return m ? { text: m.innerText.slice(0, 1600), hasGroups: /门槛快照/.test(m.innerText),
      hasHoldings: /持仓证据/.test(m.innerText) } : null;
  });
  chk('ui_evidence_modal_bound_run', !!(modal && modal.hasGroups && modal.hasHoldings && /run/.test(modal.text)),
      modal && modal.text.slice(0, 400));
  await shot(p, 'enhanced-evidence-modal-1440.png', { route: '#/rankings?board=bond_enhanced&reason=credit_issuer', viewport: '1440x900', scenario: '候选行打开筛选时证据（绑定 Gen116 run）' });
  await p.locator('.modal[data-screening-evidence]').click({ position: { x: 5, y: 5 } }).catch(() => {});
  await sleep(200);
  const cmpBtns = p.locator('#rank-body .layer-table tbody tr button', { hasText: '对比' });
  await cmpBtns.nth(0).click();
  await sleep(500);
  await p.locator('#rank-body .layer-table tbody tr button', { hasText: '对比' }).nth(1).click();
  await p.waitForFunction(() => /已选\s*2\/3/.test((document.getElementById('cmp-bar') || {}).innerText || ''), null, { timeout: 6000 });
  const cmpBar = await p.evaluate(() => ({
    bar: (document.getElementById('cmp-bar') || {}).innerText || '',
    codes: (typeof state !== 'undefined' && state.compareCodes) || [],
  }));
  chk('ui_compare_two_candidates', /已选 2\/3/.test(cmpBar.bar) && /去对比/.test(cmpBar.bar) &&
      cmpBar.codes.length === 2, JSON.stringify(cmpBar));
  await p.click('#cmp-bar button');
  await p.waitForFunction(() => /对比/.test((document.getElementById('main') || {}).innerText || ''), null, { timeout: 10000 }).catch(() => {});
  await sleep(1500);
  const cmpPage = await p.evaluate(() => ({ hash: location.hash, text: (document.getElementById('main') || {}).innerText.slice(0, 1200) }));
  chk('ui_compare_page_loads_selected', /codes=/.test(cmpPage.hash) && /近1年|区间|净值|指标/.test(cmpPage.text),
      { hash: cmpPage.hash, text: cmpPage.text.slice(0, 300) });
  await shot(p, 'compare-two-candidates-1440.png', { route: cmpPage.hash, viewport: '1440x900', scenario: '增强候选两只进入对比页' });

  // 切期限（区间累计/年化）与风格筛选
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 });
  await p.click('button:has-text("年化")');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 });
  await sleep(500);
  const annualView = await p.evaluate(() => ({
    head: (document.querySelector('#rank-body .layer-table thead') || {}).innerText || '',
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
  }));
  chk('ui_period_toggle_annual_layer', /1年年化/.test(annualView.head) && annualView.rows === 18,
      JSON.stringify(annualView));
  await p.click('button:has-text("区间累计")');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 });
  await sleep(400);
  await p.selectOption('#style', 'bond_primary_enhanced');
  await p.click('button[onclick="applyFilters()"]');
  await p.waitForFunction(() => {
    const rows = Array.from(document.querySelectorAll('#rank-body .layer-table tbody tr'));
    return rows.length > 0 && rows.length < 18 && rows.every(r => /一级债基/.test(r.innerText));
  }, null, { timeout: 10000 });
  const styleView = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 500) }));
  chk('ui_style_filter_consistent', styleView.rows > 0 && /一级债基/.test(styleView.body), JSON.stringify(styleView));
  await p.selectOption('#style', '');
  await p.fill('#q', 'zzzz-no-such-fund');
  await p.click('button[onclick="applyFilters()"]');
  await p.waitForFunction(() => /没有这类候选/.test((document.getElementById('rank-body') || {}).innerText || ''), null, { timeout: 8000 });
  const emptyView = await p.evaluate(() => ({ body: (document.getElementById('rank-body') || {}).innerText.slice(0, 300) }));
  chk('ui_empty_filter_explained', /当前筛选条件下没有这类候选/.test(emptyView.body), emptyView.body);
  await p.fill('#q', '');
  await p.click('button[onclick="applyFilters()"]');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 });

  // ── 1440：动态研究视图 ─────────────────────────────────────
  await go(p, '/rankings?board=bond_enhanced&layer=dynamic');
  await p.waitForSelector('#dyn-filters', { timeout: 30000 });
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(400);
  const dynPage = await p.evaluate(() => ({
    text: (document.getElementById('rank-body') || {}).innerText.slice(0, 2400),
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    styleRows: document.querySelectorAll('#dyn-style-summary tbody tr').length,
    hasLine: /综合分\s*[\d.]+\s*\/\s*动态线/.test((document.getElementById('rank-body') || {}).innerText || ''),
    hasFee: /费后净收益|费后\s/.test((document.getElementById('rank-body') || {}).innerText || ''),
    stageOpts: Array.from(document.querySelectorAll('#dyn-stage option')).map(x => x.innerText),
    meta: (document.getElementById('rank-meta') || {}).innerText || '',
  }));
  facts.dynamic_page = dynPage;
  chk('ui_dynamic_research_view_428_229_6',
      /428/.test(dynPage.text) && /229/.test(dynPage.text) && /动态研究候选 6/.test(dynPage.text) &&
      dynPage.rows === 50 && dynPage.hasLine && dynPage.hasFee &&
      dynPage.styleRows === 3 && dynPage.stageOpts.some(x => /动态研究候选/.test(x)),
      { rows: dynPage.rows, styleRows: dynPage.styleRows, meta: dynPage.meta });
  await shot(p, 'enhanced-dynamic-research-1440.png', { route: '#/rankings?board=bond_enhanced&layer=dynamic', viewport: '1440x900', scenario: '增强动态研究视图（RESEARCH_ONLY，428 过线/229 家族/6 研究候选）' });

  // 分页
  await p.click('button:has-text("下一页")');
  await p.waitForFunction(() => /51–100/.test((document.getElementById('rank-meta') || {}).innerText || ''), null, { timeout: 8000 });
  const page2 = await p.evaluate(() => ({ meta: (document.getElementById('rank-meta') || {}).innerText || '' }));
  chk('ui_dynamic_pagination', /51–100/.test(page2.meta), page2.meta);

  // 动态筛选 + 导出 + 证据
  await p.selectOption('#dyn-stage', 'research_candidate');
  await p.click('#dyn-filters button.primary');
  await p.waitForFunction(() => {
    const rows = Array.from(document.querySelectorAll('#rank-body .layer-table tbody tr'));
    return rows.length === 6 && rows.every(r => /动态研究候选/.test(r.innerText));
  }, null, { timeout: 10000 });
  const dynFiltered = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1600),
  }));
  chk('ui_dynamic_stage_filter_6_research_candidates',
      dynFiltered.rows === 6 && /010803/.test(dynFiltered.body) && /003167/.test(dynFiltered.body),
      JSON.stringify({ rows: dynFiltered.rows }));
  const csv2 = await downloadCsv(p, 'button:has-text("导出 CSV")', 'enhanced-dynamic-research-candidates.csv');
  const lines2 = csvLines(csv2.text);
  chk('ui_dynamic_export_matches_filter_6_rows',
      lines2.length === 7 && lines2[0].includes('同类费后中位%') && lines2[0].includes('缺证约束') &&
      lines2.slice(1).every(x => x.includes('动态研究候选')),
      { bytes: csv2.bytes, lines: lines2.length, header: lines2[0].slice(0, 300) });
  await p.locator('#rank-body .layer-table tbody tr button', { hasText: '证据' }).first().click();
  await p.waitForSelector('.modal[data-screening-evidence] .modal-head', { timeout: 9000 }).catch(() => {});
  await sleep(700);
  const dynModal = await p.evaluate(() => {
    const m = document.querySelector('.modal[data-screening-evidence]');
    return m ? m.innerText.slice(0, 1000) : '';
  });
  chk('ui_dynamic_evidence_modal', /门槛快照/.test(dynModal) && /持仓证据/.test(dynModal), dynModal.slice(0, 300));
  await p.locator('.modal[data-screening-evidence]').click({ position: { x: 5, y: 5 } }).catch(() => {});
  await shot(p, 'enhanced-dynamic-filtered-1440.png', { route: '#/rankings?board=bond_enhanced&layer=dynamic', viewport: '1440x900', scenario: '动态研究筛选出 6 个研究候选（含 2 个正式成员）' });

  // ── 1440：分榜视角 ──────────────────────────────────────────
  await go(p, '/rankings?board=bond_watch');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(500);
  const watchView = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1500),
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_watch_status_view_and_violations',
      /实际状态视图/.test(watchView.note) && /已证超限\s*7/.test(watchView.note) &&
      /持仓待核\s*78/.test(watchView.note) && /持仓超限/.test(watchView.body),
      JSON.stringify({ note: watchView.note.slice(0, 300), rows: watchView.rows }));
  await shot(p, 'watch-status-1440.png', { route: '#/rankings?board=bond_watch', viewport: '1440x900', scenario: '观察榜实际状态视图（7 已证超限 / 78 待核）' });

  await go(p, '/rankings?board=bond_core');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(500);
  const coreView = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_core_screen_view_3_explained',
      /筛选视角/.test(coreView.note) && /当前合格候选 3 只/.test(coreView.note) &&
      /未凑满 50 名额/.test(coreView.note) && coreView.rows === 3,
      JSON.stringify(coreView));
  await shot(p, 'core-screen-view-1440.png', { route: '#/rankings?board=bond_core', viewport: '1440x900', scenario: '核心精选筛选视角（3 只，未凑满名额）' });

  await go(p, '/rankings?board=bond_core10');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForFunction(() => /组合工具状态/.test((document.getElementById('board-view-note') || {}).innerText || ''), null, { timeout: 12000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(400);
  const core10View = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_core10_portfolio_tool_not_diversified',
      /组合工具/.test(core10View.note) && /当前仅 1 只合格成员/.test(core10View.note) &&
      /暂无满足约束的分散组合/.test(core10View.note) && core10View.rows === 1,
      JSON.stringify(core10View));
  await shot(p, 'core10-portfolio-tool-1440.png', { route: '#/rankings?board=bond_core10', viewport: '1440x900', scenario: '收益精选组合工具（1 只，无分散组合）' });

  await go(p, '/rankings?board=bond_long');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(400);
  const longView = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_long_screen_view_1_explained',
      /筛选视角（长期）/.test(longView.note) && /当前合格候选 1 只/.test(longView.note) &&
      /未凑满 20 名额/.test(longView.note) && longView.rows === 1, JSON.stringify(longView));
  await shot(p, 'long-screen-view-1440.png', { route: '#/rankings?board=bond_long', viewport: '1440x900', scenario: '长期核心筛选视角（1 只，长期证据不足）' });

  await go(p, '/rankings?board=bond_locked');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(400);
  const lockedView = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_locked_status_view_9_pending',
      /实际状态视图（持有期）/.test(lockedView.note) && /持仓待核\s*9/.test(lockedView.note) &&
      lockedView.rows === 9, JSON.stringify(lockedView));

  await go(p, '/rankings?board=bond_rookie');
  await p.waitForSelector('#board-view-note .notice', { timeout: 10000 });
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 });
  await sleep(400);
  const rookieView = await p.evaluate(() => ({
    note: (document.getElementById('board-view-note') || {}).innerText || '',
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1200),
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_rookie_short_history_no_conclusion',
      /短历史视图/.test(rookieView.note) && /无冻结结论\s*30/.test(rookieView.note) &&
      /无结论/.test(rookieView.body) && rookieView.rows === 30,
      JSON.stringify({ note: rookieView.note.slice(0, 300), rows: rookieView.rows }));
  await shot(p, 'rookie-short-history-1440.png', { route: '#/rankings?board=bond_rookie', viewport: '1440x900', scenario: '新锐榜短历史视图（30 只无冻结持仓结论）' });

  // ── 390：移动端首屏必须有实际候选行 ────────────────────────
  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(600);
  const mob = await p.evaluate(() => {
    const rows = document.querySelectorAll('#rank-body .layer-table tbody tr');
    const first = rows[0] ? rows[0].getBoundingClientRect() : null;
    const details = document.querySelector('details.layer-filter-details');
    return {
      viewport: innerWidth, scroll: document.documentElement.scrollWidth,
      rows: rows.length, firstTop: first ? Math.round(first.top) : null,
      firstBottom: first ? Math.round(first.bottom) : null,
      innerHeight, filterOpen: details ? details.open : null,
      theadHidden: (() => { const h = document.querySelector('.layer-wrap thead'); return !!h && getComputedStyle(h).display === 'none'; })(),
      body: (document.getElementById('rank-body') || {}).innerText.slice(0, 700),
    };
  });
  facts.mobile_enhanced = mob;
  chk('mobile_enhanced_first_screen_has_candidate_row',
      mob.scroll <= mob.viewport + 2 && mob.rows === 18 && mob.theadHidden &&
      mob.filterOpen === false && mob.firstTop != null && mob.firstTop >= 0 && mob.firstTop < mob.innerHeight &&
      /持仓待核|正式入选/.test(mob.body),
      JSON.stringify(mob));
  await shot(p, 'enhanced-research-390.png', { route: '#/rankings?board=bond_enhanced', viewport: '390x844', scenario: '移动端增强研究候选首屏（筛选折叠，可见实际候选行）' });

  await p.locator('details.layer-filter-details > summary').click();
  await sleep(300);
  await p.selectOption('#lf-reason', 'unknown:credit_issuer');
  await p.click('#layer-filters button.primary');
  await p.waitForFunction(() => document.querySelectorAll('#rank-body .layer-table tbody tr').length === 15, null, { timeout: 10000 });
  const mobFilter = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    scroll: document.documentElement.scrollWidth, viewport: innerWidth,
  }));
  chk('mobile_single_reason_filter_15_rows', mobFilter.rows === 15 && mobFilter.scroll <= mobFilter.viewport + 2,
      JSON.stringify(mobFilter));
  await shot(p, 'enhanced-credit-filter-390.png', { route: '#/rankings?board=bond_enhanced&reason=credit_issuer', viewport: '390x844', scenario: '移动端单项发行人集中度筛选 15 个份额' });

  await go(p, '/rankings?board=bond_enhanced&layer=dynamic');
  await p.waitForSelector('#dyn-style-summary', { state: 'attached', timeout: 30000 });
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(600);
  const mobDyn = await p.evaluate(() => {
    const rows = document.querySelectorAll('#rank-body .layer-table tbody tr');
    const first = rows[0] ? rows[0].getBoundingClientRect() : null;
    return {
      rows: rows.length, scroll: document.documentElement.scrollWidth, viewport: innerWidth,
      firstTop: first ? Math.round(first.top) : null, innerHeight,
      body: (document.getElementById('rank-body') || {}).innerText.slice(0, 900),
    };
  });
  chk('mobile_dynamic_view_usable',
      mobDyn.scroll <= mobDyn.viewport + 2 && mobDyn.rows === 50 &&
      mobDyn.firstTop != null && mobDyn.firstTop < mobDyn.innerHeight &&
      /动态研究视图/.test(mobDyn.body) && /综合分/.test(mobDyn.body),
      JSON.stringify(mobDyn));
  await shot(p, 'enhanced-dynamic-390.png', { route: '#/rankings?board=bond_enhanced&layer=dynamic', viewport: '390x844', scenario: '移动端动态研究视图（RESEARCH_ONLY）' });

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = {
    captured_at: new Date().toISOString(), generation: pub.data && pub.data.generation,
    shots: shots.length, checks: checks.length,
    passed: checks.filter(c => c.pass).length, failed: checks.filter(c => !c.pass),
    page_errors: errs,
  };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ generation: result.generation, shots: shots.length, checks: checks.length,
    passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

/* Stage 6.39 生产验收：动态 v2 证据/硬门、基金深链、正式/研究证据分离、390 首屏。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage639/deployed');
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
  const abs = path.join(OUT, filename); await dl.saveAs(abs);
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
  const enhanced = await api(p, '/api/v1/rankings/layers?board=bond_enhanced');
  const runId = (pub.data && pub.data.run_id) || '';
  const dynamic = await api(p, '/api/v1/research/enhanced_dynamic?run_id=' + encodeURIComponent(runId));
  facts.health = health.data; facts.publication = pub.data;
  facts.enhanced = enhanced.data;
  facts.dynamic = Object.assign({}, dynamic.data, {
    candidates: (dynamic.data && dynamic.data.candidates || []).slice(0, 20),
    candidates_truncated: ((dynamic.data && dynamic.data.candidates) || []).length,
  });

  chk('health_1_8_7', health.data && health.data.code_version === '1.8.7',
      health.data && { version: health.data.code_version, tables: health.data.tables });
  chk('publication_gen118', pub.data && pub.data.generation === 118 &&
      pub.data.run_id === '20261222T073841-screen-3be3d1',
      pub.data && { generation: pub.data.generation, run_id: pub.data.run_id, boards: pub.data.counts });
  const ec = (enhanced.data || {}).counts || {};
  chk('enhanced_layers_17_14_families',
      ec.formal === 2 && ec.holdings_pending === 15 && ec.holdings_pending_families === 12 &&
      ec.research_candidates === 17 && ec.research_families === 14 && ec.near_miss === 42,
      JSON.stringify(ec));
  const dd = dynamic.data || {}, dc = dd.counts || {};
  const rc = (dd.candidates || []).filter(x => x.stage === 'research_candidate').map(x => x.fcode).sort();
  chk('dynamic_v2_counts_and_hard_gates',
      dd.strategy === 'enhanced_dynamic_v2' && dd.research_only === true &&
      dc.dynamic_passed_shares === 422 && dc.dynamic_passed_families === 226 &&
      dc.history_3y_blocked === 87 && dc.absolute_mdd_blocked === 55 &&
      dc.manager_blocked === 81 && dc.risk_blocked === 6 && dc.holdings_pending === 188 &&
      dc.holdings_no_data === 0 && dc.downstream_qualified_pre_fold === 5 &&
      dc.research_candidates === 4 && dc.family_folded === 1 &&
      rc.join(',') === '003167,010803,290009,530009',
      JSON.stringify({ counts: dc, research: rc }));
  const feeCand = (dd.candidates || []).find(x => x.fcode === '010803') || {};
  chk('dynamic_fee_model_no_recurring_double_count',
      feeCand.fee_evidence && feeCand.fee_evidence.recurring_fee_note &&
      feeCand.fee_evidence.transaction_cost_pct != null &&
      Math.abs(Number(feeCand.net_return_pct) - Number(feeCand.absolute_return_pct)) < 1.0 &&
      feeCand.absolute_return_pct != null && feeCand.window_evidence && feeCand.window_evidence.valid === true,
      JSON.stringify({ net: feeCand.net_return_pct, abs: feeCand.absolute_return_pct,
        fee: feeCand.fee_evidence && { p: feeCand.fee_evidence.purchase_fee_pct,
          r: feeCand.fee_evidence.redemption_1y_pct, tx: feeCand.fee_evidence.transaction_cost_pct } }));
  const byStage = {};
  (dd.candidates || []).forEach(x => { byStage[x.fcode] = x; });
  chk('hard_gate_examples_016670_024095',
      byStage['016670'] && byStage['016670'].stage === 'absolute_mdd_blocked' &&
      byStage['024095'] && byStage['024095'].stage === 'history_3y_blocked',
      JSON.stringify({ a: byStage['016670'] && byStage['016670'].stage,
        b: byStage['024095'] && byStage['024095'].stage }));

  // ── 1440：基金深链 + 研究/正式证据分离 ─────────────────────
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(400);
  const enh = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    meta: (document.getElementById('rank-meta') || {}).innerText || '',
    fundHref: (document.querySelector('#rank-body .lt-fund a') || {}).getAttribute('href'),
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 900),
  }));
  facts.enhanced_page = enh;
  chk('ui_enhanced_17_rows_meta_consistent',
      enh.rows === 17 && /共 17 份额 \/ 14 家族/.test(enh.meta) &&
      /14 家族（正式 2 家族 \+ 待核 12 家族）/.test(enh.body) &&
      /\?run_id=/.test(enh.fundHref || '') && !/&run_id=/.test(enh.fundHref || ''),
      JSON.stringify({ rows: enh.rows, meta: enh.meta, href: enh.fundHref }));
  await shot(p, 'enhanced-research-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强研究候选 17 份额/14 家族与正确 run_id 深链' });

  // 点基金名应能打开详情（不再出现未找到基金）
  await p.locator('#rank-body .lt-fund a').first().click();
  await p.waitForSelector('#fund-body', { timeout: 10000 });
  await sleep(900);
  const fundPage = await p.evaluate(() => ({
    hash: location.hash,
    text: (document.getElementById('main') || {}).innerText.slice(0, 700),
  }));
  facts.fund_page = fundPage;
  chk('ui_fund_name_deeplink_loads',
      /#\/fund\/[0-9]{6}\?run_id=/.test(fundPage.hash) &&
      !/未找到基金/.test(fundPage.text) && /基金|净值|持仓/.test(fundPage.text),
      JSON.stringify({ hash: fundPage.hash, text: fundPage.text.slice(0, 260) }));
  await shot(p, 'fund-detail-deeplink-1440.png', { route: fundPage.hash, viewport: '1440x900', scenario: '从增强候选基金名进入详情（run_id 查询参数）' });

  // 动态研究视图
  await go(p, '/rankings?board=bond_enhanced&layer=dynamic');
  await p.waitForSelector('#dyn-style-summary', { state: 'attached', timeout: 30000 });
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(400);
  const dynPage = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: (document.getElementById('rank-body') || {}).innerText.slice(0, 2200),
    meta: (document.getElementById('rank-meta') || {}).innerText || '',
    hasResearchBtn: /研究证据/.test((document.getElementById('rank-body') || {}).innerText || ''),
    hasFormalBtn: /正式证据/.test((document.getElementById('rank-body') || {}).innerText || ''),
  }));
  facts.dynamic_page = dynPage;
  chk('ui_dynamic_v2_counts_and_evidence_buttons',
      dynPage.rows === 50 && /422/.test(dynPage.text) && /226/.test(dynPage.text) &&
      /原3年历史阻断 87/.test(dynPage.text) && /绝对回撤上限阻断 55/.test(dynPage.text) &&
      /动态研究候选 4/.test(dynPage.text) && dynPage.hasResearchBtn && dynPage.hasFormalBtn,
      { rows: dynPage.rows, meta: dynPage.meta, text: dynPage.text.slice(0, 600) });
  await shot(p, 'enhanced-dynamic-v2-1440.png', { route: '#/rankings?board=bond_enhanced&layer=dynamic', viewport: '1440x900', scenario: '动态研究 v2 计数、硬门与双证据入口' });

  // 阶段筛选研究候选 4
  await p.selectOption('#dyn-stage', 'research_candidate');
  await p.click('#dyn-filters button.primary');
  await p.waitForFunction(() => {
    const rows = Array.from(document.querySelectorAll('#rank-body .layer-table tbody tr'));
    return rows.length === 4 && rows.every(r => /动态研究候选/.test(r.innerText));
  }, null, { timeout: 10000 });
  const dynFiltered = await p.evaluate(() => ({
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 1500),
  }));
  chk('ui_dynamic_research_candidates_4', dynFiltered.rows === 4 &&
      /010803/.test(dynFiltered.body) && /003167/.test(dynFiltered.body) &&
      /290009/.test(dynFiltered.body) && /530009/.test(dynFiltered.body),
      JSON.stringify({ rows: dynFiltered.rows }));

  // 研究证据弹窗（不是正式筛选卡）
  await p.locator('#rank-body .layer-table tbody tr button', { hasText: '研究证据' }).first().click();
  await p.waitForSelector('.modal[data-dynamic-evidence]', { timeout: 9000 }).catch(() => {});
  await sleep(500);
  const dynModal = await p.evaluate(() => {
    const m = document.querySelector('.modal[data-dynamic-evidence]');
    return m ? { text: m.innerText.slice(0, 2200) } : null;
  });
  chk('ui_dynamic_evidence_modal_separate',
      !!(dynModal && /动态研究证据/.test(dynModal.text) && /RESEARCH_ONLY/.test(dynModal.text) &&
        /费用与净收益/.test(dynModal.text) && /硬门与证据/.test(dynModal.text) &&
        /持续费/.test(dynModal.text) && /动态线/.test(dynModal.text)),
      dynModal && dynModal.text.slice(0, 600));
  await shot(p, 'dynamic-evidence-modal-1440.png', { route: '#/rankings?board=bond_enhanced&layer=dynamic', viewport: '1440x900', scenario: '动态研究证据弹窗（费用/收益链/硬门）' });
  await p.locator('.modal[data-dynamic-evidence]').click({ position: { x: 5, y: 5 } }).catch(() => {});
  await sleep(200);

  // 正式证据仍可打开（独立卡片）
  await p.locator('#rank-body .layer-table tbody tr button', { hasText: '正式证据' }).first().click();
  await p.waitForSelector('.modal[data-screening-evidence] .modal-head', { timeout: 9000 }).catch(() => {});
  await sleep(500);
  const formalModal = await p.evaluate(() => {
    const m = document.querySelector('.modal[data-screening-evidence]');
    return m ? m.innerText.slice(0, 800) : '';
  });
  chk('ui_formal_evidence_modal_separate',
      /门槛快照/.test(formalModal) && /持仓证据/.test(formalModal),
      formalModal.slice(0, 300));
  await p.locator('.modal[data-screening-evidence]').click({ position: { x: 5, y: 5 } }).catch(() => {});
  await sleep(200);

  // 导出 4 行
  const csv = await downloadCsv(p, 'button:has-text("导出 CSV")', 'dynamic-v2-research-candidates.csv');
  const lines = csvLines(csv.text);
  chk('ui_dynamic_export_4_rows',
      lines.length === 5 && lines[0].includes('同类费后中位%') && lines[0].includes('缺证约束'),
      { bytes: csv.bytes, lines: lines.length, header: lines[0].slice(0, 260) });

  // 016670 / 024095 硬门展示（重置阶段筛选为全部）
  await p.selectOption('#dyn-stage', 'all');
  await p.fill('#dyn-q', '016670');
  await p.click('#dyn-filters button.primary');
  await p.waitForFunction(() => /016670/.test((document.getElementById('rank-body') || {}).innerText || ''), null, { timeout: 8000 });
  await sleep(300);
  const h016 = await p.evaluate(() => (document.getElementById('rank-body') || {}).innerText.slice(0, 900));
  chk('ui_016670_absolute_mdd_blocked', /绝对回撤上限阻断/.test(h016) && /11\.57%/.test(h016), h016.slice(0, 400));
  await p.fill('#dyn-q', '024095');
  await p.click('#dyn-filters button.primary');
  await p.waitForFunction(() => /024095/.test((document.getElementById('rank-body') || {}).innerText || ''), null, { timeout: 8000 });
  await sleep(300);
  const h024 = await p.evaluate(() => (document.getElementById('rank-body') || {}).innerText.slice(0, 900));
  chk('ui_024095_history_blocked', /原3年历史门阻断/.test(h024), h024.slice(0, 400));

  // 390 移动端首屏
  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 15000 });
  await sleep(600);
  const mob = await p.evaluate(() => {
    const rows = document.querySelectorAll('#rank-body .layer-table tbody tr');
    const first = rows[0] ? rows[0].getBoundingClientRect() : null;
    const details = document.querySelector('details.layer-filter-details');
    return { viewport: innerWidth, scroll: document.documentElement.scrollWidth, rows: rows.length,
      firstTop: first ? Math.round(first.top) : null, innerHeight,
      filterOpen: details ? details.open : null,
      meta: (document.getElementById('rank-meta') || {}).innerText || '',
      body: (document.getElementById('rank-body') || {}).innerText.slice(0, 700) };
  });
  chk('mobile_enhanced_first_screen_row_17',
      mob.scroll <= mob.viewport + 2 && mob.rows === 17 && mob.filterOpen === false &&
      mob.firstTop != null && mob.firstTop < mob.innerHeight &&
      /共 17 份额 \/ 14 家族/.test(mob.meta) && /持仓待核|正式入选/.test(mob.body),
      JSON.stringify(mob));
  await shot(p, 'enhanced-research-390.png', { route: '#/rankings?board=bond_enhanced', viewport: '390x844', scenario: '移动端增强研究候选首屏与计数一致' });

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = { captured_at: new Date().toISOString(), generation: pub.data && pub.data.generation,
    shots: shots.length, checks: checks.length, passed: checks.filter(c => c.pass).length,
    failed: checks.filter(c => !c.pass), page_errors: errs };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ generation: result.generation, shots: shots.length, checks: checks.length,
    passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

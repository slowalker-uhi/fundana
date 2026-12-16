/* Stage 6.30 生产验收：榜单候选分层 / 独立名额 / 持仓待核 / 收益修复 / 观察池。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage630/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {} return j || { error: r.status() }; }
async function apiText(p, u) { const r = await p.request.get(BASE + u); return await r.text(); }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 700) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(600); }
function csvRows(text) { return text.replace(/^\uFEFF/, '').trim().split(/\r?\n/).filter(Boolean).length - 1; }

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  /* ── API 事实 ─────────────────────────────────────────── */
  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const layers = {};
  for (const b of ['bond_stable', 'bond_enhanced']) layers[b] = await api(p, '/api/v1/rankings/layers?board=' + b);
  facts.layers = { stable: layers.bond_stable.data, enhanced: layers.bond_enhanced.data };
  const watch = await api(p, '/api/v1/research/enhanced_watch?limit=200'); facts.enhanced_watch = watch;
  const funds = {};
  for (const c of ['006934', '009284', '000465', '010803', '161626', '159110', '008875']) funds[c] = await api(p, '/api/v1/funds/' + c);
  facts.funds = funds;
  const peers = {};
  for (const c of ['161626', '010803']) peers[c] = await api(p, '/api/v1/funds/' + c + '/peer');
  facts.peers = peers;
  const mkt = await api(p, '/api/v1/market/summary'); facts.market = mkt.data;
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep.data && rep.data.report;
  const wlCsv = {};
  for (const q of ['', 'changed', 'formal', 'unavailable']) wlCsv[q || 'all'] = csvRows(await apiText(p, '/api/v1/watchlist?fmt=csv' + (q ? '&quick=' + q : '')));
  facts.watchlist_csv = wlCsv;
  const chg = await api(p, '/api/v1/rankings/changes'); facts.changes = chg.data;

  chk('health_1_5_0', health.data && health.data.code_version === '1.5.0', health.data && health.data.code_version);

  const L = layers.bond_stable.data || {}, E = layers.bond_enhanced.data || {};
  const cL = L.counts || {}, cE = E.counts || {};
  chk('stable_layers_consistent', cL.formal === (L.formal || []).length && cL.qualified === (L.qualified || []).length &&
      cL.qualified_hidden === (L.qualified_hidden || []).length && cL.qualified === cL.formal + cL.qualified_hidden &&
      cL.holdings_pending === (L.holdings_pending || []).length && cL.near_miss === (L.near_miss || []).length,
      JSON.stringify({ counts: cL, run: L.run_id, gen: L.generation, mode: L.quota_mode }));
  chk('candidate_layers_expose_qualified_and_hidden', cL.qualified_hidden === cL.qualified - cL.formal && cL.qualified >= 10 &&
      (L.qualified_hidden || []).every(x => !!x.reason_text) && L.quota_mode === 'independent' && L.cap === 50,
      JSON.stringify({ counts: cL, mode: L.quota_mode, cap: L.cap, sample: (L.qualified_hidden || []).slice(0, 2).map(x => [x.fcode, x.reason_text]) }));
  chk('enhanced_layers_present', cE.formal >= 1 && cE.holdings_pending >= 10 && cE.near_miss >= 30,
      JSON.stringify({ counts: cE, run: E.run_id }));
  chk('holdings_pending_has_reason', (L.holdings_pending || []).slice(0, 3).every(x => x.reason_text && x.reason_code === 'holdings_unknown'),
      JSON.stringify((L.holdings_pending || []).slice(0, 2).map(x => [x.fcode, x.style_label, x.reason_text])));
  chk('enhanced_near_miss_single_check', (E.near_miss || []).length >= 30 && (E.near_miss || []).slice(0, 5).every(x => x.reason_text),
      JSON.stringify((E.near_miss || []).slice(0, 3).map(x => [x.fcode, x.reason_code, x.reason_text])));

  const wd = (watch.data || []);
  chk('enhanced_watch_true_one_missing', wd.length > 20 && wd.length <= 150 &&
      wd.every(r => Number(r.checks_total) - Number(r.checks_passed) === 1) &&
      /正式榜当前 \d+ 只/.test((watch.meta || {}).note || '') && !/正式榜为 0 只/.test((watch.meta || {}).note || ''),
      JSON.stringify({ n: wd.length, total: (watch.meta || {}).total_near_miss, formal: (watch.meta || {}).formal_count, note: (watch.meta || {}).note }));

  const card = (code, days) => (((funds[code].data || {}).return_basis_card || {}).periods || []).find(x => x.period_days === days) || {};
  const met = (code, days) => (((funds[code].data || {}).metrics || []).find(x => x.period_days === days)) || {};
  chk('spike_006934_5y_fixed', card('006934', 1825).status_label !== '降级' && met('006934', 1825).total_return_pct > 12 && met('006934', 1825).total_return_pct < 20,
      JSON.stringify([card('006934', 1825).status_label, met('006934', 1825).total_return_pct]));
  chk('spike_009284_3y_5y_fixed', card('009284', 1095).status_label !== '降级' && card('009284', 1825).status_label !== '降级' &&
      met('009284', 1095).total_return_pct > 8 && met('009284', 1095).total_return_pct < 14 && met('009284', 1825).total_return_pct > 11 && met('009284', 1825).total_return_pct < 18,
      JSON.stringify([card('009284', 1095).status_label, met('009284', 1095).total_return_pct, met('009284', 1825).total_return_pct]));
  chk('000465_5y_degraded_not_inflated', card('000465', 1825).status_label === '降级' && met('000465', 1825).total_return_pct > 13 && met('000465', 1825).total_return_pct < 23,
      JSON.stringify([card('000465', 1825).status_label, met('000465', 1825).total_return_pct, met('000465', 1825).return_basis]));
  chk('returns_regression_hold', met('010803', 1095).total_return_pct > 9.4 && met('010803', 1095).total_return_pct < 10.6 &&
      met('008875', 1825).total_return_pct > 15.3 && met('008875', 1825).total_return_pct < 16.6 &&
      card('161626', 365).status_label === '降级' && met('161626', 365).total_return_pct < -2 && met('161626', 365).total_return_pct > -3.4 &&
      met('159110', 365).total_return_pct > 2.0 && met('159110', 365).total_return_pct < 3.0,
      JSON.stringify([met('010803', 1095).total_return_pct, met('008875', 1825).total_return_pct, met('161626', 365).total_return_pct, met('159110', 365).total_return_pct]));

  const pk = peers['161626'].data || {}, pk2 = peers['010803'].data || {};
  chk('peer_excludes_degraded', (pk.excluded || 0) >= 1 && /comparable/.test(pk.basis || '') && pk.n_peers > 20 &&
      (pk2.excluded || 0) >= 1 && pk2.n_peers > 20,
      JSON.stringify({ deg: [pk.n_peers, pk.excluded, pk.basis], ok: [pk2.n_peers, pk2.excluded] }));

  const md = mkt.data || {};
  chk('market_same_date_comparable', !!md.as_of && (md.excluded || 0) > 30 && md.n_metric >= 6000 && md.n_metric <= 7400 &&
      (md.distribution || []).reduce((a, x) => a + x.count, 0) === md.n_metric,
      JSON.stringify({ as_of: md.as_of, n_metric: md.n_metric, excluded: md.excluded, unfiltered: md.unfiltered }));

  const rf = (rep.data && rep.data.report && rep.data.report.facts) || {};
  facts.report_id = rep.data && rep.data.report && rep.data.report.report_id;
  chk('report_metric_counts_12_6', (rf.metric_contract === 'fundana-risk-2026.12.6') &&
      rf.current_metric_counts && rf.current_metric_counts.record_count > 8000,
      JSON.stringify({ contract: rf.metric_contract, counts: rf.current_metric_counts, run: rf.run && rf.run.daily_run_id }));
  chk('watchlist_csv_quick_counts', wlCsv.all === 5 && wlCsv.changed === 1 && wlCsv.formal === 1 && wlCsv.unavailable === 1, JSON.stringify(wlCsv));

  /* ── 首页 ─────────────────────────────────────────────── */
  await go(p, '/overview');
  await shot(p, 'overview-1440.png', { route: '#/overview', viewport: '1440x900', scenario: 'v1.5.0 首页研究摘要' });
  const otext = await p.locator('body').innerText();
  chk('overview_workbench_visible', /今日研究摘要/.test(otext) && /我的自选动态/.test(otext), otext.slice(0, 200));

  /* ── 稳健榜：候选分层 ─────────────────────────────────── */
  await go(p, '/rankings?board=bond_stable');
  await p.waitForSelector('#rank-layers button[data-layer="qualified"]', { timeout: 8000 }).catch(() => {});
  await p.waitForSelector('#rank-body table tbody tr', { timeout: 8000 }).catch(() => {});
  const bar = await p.evaluate(() => Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')));
  chk('stable_layer_bar_visible', bar.length === 4 && /正式入选/.test(bar[0]) && /全部合格候选/.test(bar[1]) && /持仓待核/.test(bar[2]) && /接近门槛/.test(bar[3]), JSON.stringify(bar));
  const formalRows = await p.evaluate(() => document.querySelectorAll('#rank-body table tbody tr').length);
  await shot(p, 'rankings-stable-formal-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '稳健榜：双榜独立名额 + 候选分层条' });

  await p.locator('#rank-layers button[data-layer="qualified"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {});
  await sleep(300);
  const q = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length, text: document.querySelector('#rank-body').innerText.slice(0, 200), hash: location.hash }));
  chk('stable_qualified_layer', q.rows === (cL.qualified || 0) && /#\d/.test(q.text) && /合格未展示|正式入选/.test(q.text), JSON.stringify(q).slice(0, 400));
  await shot(p, 'rankings-stable-qualified-1440.png', { route: '#/rankings?board=bond_stable&layer=qualified', viewport: '1440x900', scenario: '全部合格候选（含正式入选，标注状态）' });

  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForFunction(() => ((document.querySelector('#rank-body') || {}).innerText || '').indexOf('持仓待核 ') >= 0, null, { timeout: 8000 }).catch(() => {});
  await sleep(300);
  const pd = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length, text: document.querySelector('#rank-body').innerText.slice(0, 300), hash: location.hash }));
  chk('stable_pending_layer_visible', pd.rows === (cL.holdings_pending || 0) && pd.rows > 10 && /持仓待核/.test(pd.text) && /持仓证据不足/.test(pd.text) && /layer=pending/.test(pd.hash), JSON.stringify(pd).slice(0, 500));
  await p.evaluate(() => { const el = document.querySelector('#rank-layers'); if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 70); });
  await shot(p, 'rankings-stable-pending-1440.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '1440x900', scenario: '稳健榜持仓待核（真实持仓证据不足原因）' });

  await p.locator('#rank-layers button[data-layer="near"]').click();
  await sleep(500);
  const near = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length, text: document.querySelector('#rank-body').innerText.slice(0, 160) }));
  chk('stable_near_layer_reachable', near.rows >= 1 && /接近门槛|综合分未达门槛|未达门槛/.test(near.text), JSON.stringify(near).slice(0, 300));

  /* ── 增强榜：分层 + 持仓待核 ───────────────────────────── */
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-layers button[data-layer="pending"]', { timeout: 8000 }).catch(() => {});
  await p.waitForSelector('#rank-body table tbody tr', { timeout: 8000 }).catch(() => {});
  const eb = await p.evaluate(() => ({ bar: Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')), rows: document.querySelectorAll('#rank-body table tbody tr').length }));
  chk('enhanced_board_formal_visible', eb.rows === cE.formal && eb.rows >= 1 && /正式入选/.test(eb.bar[0] || ''), JSON.stringify(eb));
  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {});
  await sleep(300);
  const ep = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length, text: document.querySelector('#rank-body').innerText.slice(0, 240) }));
  chk('enhanced_pending_layer_visible', ep.rows === (cE.holdings_pending || 0) && ep.rows >= 10 && /持仓待核/.test(ep.text) && /待核/.test(ep.text), JSON.stringify(ep).slice(0, 400));
  await p.evaluate(() => { const el = document.querySelector('#rank-layers'); if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 70); });
  await shot(p, 'rankings-enhanced-pending-1440.png', { route: '#/rankings?board=bond_enhanced&layer=pending', viewport: '1440x900', scenario: '增强榜持仓待核（历史只有 1 只正式，现可直接研究 17 只待核）' });

  /* ── 增强观察池：真实仅差一项 + 正确列名 ──────────────── */
  await go(p, '/rankings?board=bond_enhanced_watch');
  await p.waitForSelector('#rank-body tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(500);
  const ew = await p.evaluate(() => ({ text: (document.querySelector('#rank-body') || {}).innerText || '', meta: (document.querySelector('#rank-meta') || {}).innerText || '', head: Array.from(document.querySelectorAll('#rank-body thead th')).map(x => x.innerText) }));
  chk('enhanced_watch_ui_truthful', /评价年化\(1\/3年混合\)/.test(ew.text) && /严格七项不足/.test(ew.text) && /10\/11/.test(ew.text) && !/正式榜为 0 只/.test(ew.text) && /研究池显示 36 \/ \d+/.test(ew.meta),
      JSON.stringify({ meta: ew.meta, head: ew.head, text: ew.text.slice(0, 260) }).slice(0, 600));
  await shot(p, 'enhanced-watch-1440.png', { route: '#/rankings?board=bond_enhanced_watch', viewport: '1440x900', scenario: '增强观察池：真实仅差一项（10/11）与正确指标名称' });

  /* ── 基金详情：收益尖峰修复证据卡 ────────────────────── */
  for (const code of ['006934', '000465']) {
    await go(p, '/fund/' + code);
    await p.waitForSelector('#return-basis-card', { timeout: 10000 }).catch(() => {});
    const c = await p.evaluate(() => { const el = document.querySelector('#return-basis-card'); return { present: !!el, text: el ? el.innerText.replace(/\s+/g, ' ').slice(0, 480) : '' }; });
    if (code === '006934') chk('fund_006934_card_ui', c.present && /近5年/.test(c.text) && /可核验|部分口径/.test(c.text), c.text.slice(0, 360));
    else chk('fund_000465_card_ui', c.present && /降级/.test(c.text) && /近5年/.test(c.text), c.text.slice(0, 360));
    await p.evaluate(() => { const el = document.querySelector('#return-basis-card'); if (el) window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 96); });
    await sleep(250);
    await shot(p, 'fund-' + code + '-evidence-1440.png', { route: '#/fund/' + code, viewport: '1440x900', scenario: code + ' 收益依据与数据可信度' });
  }

  /* ── 报告页 ──────────────────────────────────────────── */
  await go(p, '/report');
  await sleep(500);
  const rt = await p.locator('body').innerText();
  chk('report_ui_12_6', /2026-12-16|2026-12-15/.test(rt) && /近1年实际截止同日/.test(rt), rt.slice(0, 260));
  await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报：12.6 指标计数与自然日更' });

  /* ── 移动端 ──────────────────────────────────────────── */
  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const m = await mctx.newPage(); m.on('pageerror', e => errs.push(e.message));
  await go(m, '/rankings?board=bond_stable&layer=pending');
  await m.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(400);
  const mv = await m.evaluate(() => ({ overflow: document.documentElement.scrollWidth - innerWidth, bar: document.querySelectorAll('#rank-layers button').length, rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length, text: (document.querySelector('#rank-layers') || {}).innerText || '' }));
  chk('mobile_layers_ok', mv.bar === 4 && mv.rows >= 10 && mv.overflow <= 1, JSON.stringify(mv).slice(0, 300));
  await shot(m, 'rankings-mobile-390.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '390x844', scenario: '移动端候选分层与持仓待核' });

  chk('no_page_errors', errs.length === 0, errs.join('; '));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ stage: 'Stage 6.30', captured_at: new Date().toISOString(), version: health.data && health.data.code_version, screenshots: shots }, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, failed: checks.filter(x => !x.pass), errors: errs }, null, 2));
  await browser.close(); process.exit(checks.every(x => x.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

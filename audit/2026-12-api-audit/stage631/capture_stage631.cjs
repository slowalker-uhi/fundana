/* Stage 6.31 生产验收：持仓污染修复、12.6 Gen105、独立名额、真实分层与榜单布局。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage631/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {} return j || { error: r.status() }; }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 700) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(700); }

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const layers = {};
  for (const b of ['bond_stable', 'bond_enhanced']) layers[b] = await api(p, '/api/v1/rankings/layers?board=' + b);
  facts.layers = { stable: layers.bond_stable.data, enhanced: layers.bond_enhanced.data };
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep.data && rep.data.report;
  const funds = {};
  for (const c of ['010803', '017509', '006934']) funds[c] = await api(p, '/api/v1/funds/' + c);
  facts.funds = funds;
  const rk = await api(p, '/api/v1/rankings?board=bond_stable'); facts.rankings_stable = rk.meta || {};
  const chg = await api(p, '/api/v1/rankings/changes'); facts.changes = chg.data;

  chk('health_1_6_0', health.data && health.data.code_version === '1.6.0', health.data && health.data.code_version);
  const L = layers.bond_stable.data || {}, E = layers.bond_enhanced.data || {};
  const cL = L.counts || {}, cE = E.counts || {};
  chk('gen106_12_6_independent', rk.meta && rk.meta.generation === 106 && L.quota_mode === 'independent' && L.cap === 50,
      JSON.stringify({ gen: rk.meta && rk.meta.generation, mode: L.quota_mode, cap: L.cap, run: L.run_id }));
  chk('stable_formal_recovered', cL.formal === 11 && cL.qualified === cL.formal + cL.qualified_hidden &&
      cL.qualified_hidden === 0 && cL.holdings_pending >= 90 && cL.holdings_violation >= 2,
      JSON.stringify(cL));
  chk('enhanced_layers_truthful', cE.formal === 0 && cE.qualified === 0 && cE.holdings_pending >= 10 &&
      cE.near_miss >= 50 && (E.holdings_pending || []).some(x => x.fcode === '010803'),
      JSON.stringify({ counts: cE, has010803: (E.holdings_pending || []).some(x => x.fcode === '010803') }));
  chk('holdings_violation_separated', (L.holdings_violation || []).some(x => x.fcode === '017509') &&
      !(L.holdings_pending || []).some(x => x.fcode === '017509') &&
      (L.holdings_violation || []).every(x => /超限/.test(x.reason_text || '')),
      JSON.stringify((L.holdings_violation || []).map(x => [x.fcode, x.reason_text])));
  const rf = (rep.data && rep.data.report && rep.data.report.facts) || {};
  const cov = rf.coverage || {};
  chk('report_gen106_contract_12_6', rf.metric_contract === 'fundana-risk-2026.12.6' &&
      rf.formal_publication && rf.formal_publication.generation === 106 &&
      cov.qualified === true && cov.due_strict_97 && cov.due_strict_97.pass === true && cov.due_strict_97.pct >= 97,
      JSON.stringify({ contract: rf.metric_contract, pub: rf.formal_publication, strict: cov.due_strict_97 && cov.due_strict_97.pct }));
  chk('holdings_010803_repaired_to_q3', !(L.formal || []).some(x => x.fcode === '010803') &&
      (E.holdings_pending || []).some(x => x.fcode === '010803' && x.report_period === '2026Q3' && /证据不足/.test(x.reason_text || '')),
      JSON.stringify((E.holdings_pending || []).find(x => x.fcode === '010803')));
  const m = (c, d) => ((funds[c].data || {}).metrics || []).find(x => x.period_days === d) || {};
  chk('returns_12_6_hold', m('010803', 1095).total_return_pct > 9.4 && m('010803', 1095).total_return_pct < 10.6 &&
      m('006934', 1825).total_return_pct > 14 && m('006934', 1825).total_return_pct < 17,
      JSON.stringify([m('010803', 1095).total_return_pct, m('006934', 1825).total_return_pct]));

  /* 稳健榜：主表在变化中心上方 + 5 个分层按钮 */
  await go(p, '/rankings?board=bond_stable');
  await p.waitForSelector('#rank-layers button[data-layer="qualified"]', { timeout: 8000 }).catch(() => {});
  await p.waitForSelector('#rank-body table tbody tr', { timeout: 8000 }).catch(() => {});
  const bar = await p.evaluate(() => Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')));
  chk('stable_layer_bar_5_buttons', bar.length === 5 && /正式入选 11/.test(bar[0]) && /全部合格候选 11/.test(bar[1]) &&
      /持仓待核 102/.test(bar[2]) && /持仓超限 2/.test(bar[3]) && /接近门槛 594/.test(bar[4]), JSON.stringify(bar));
  const layout = await p.evaluate(() => {
    const row = document.querySelector('#rank-body tbody tr');
    const changes = document.getElementById('rank-changes');
    return { rows: document.querySelectorAll('#rank-body tbody tr').length, rowTop: row ? row.getBoundingClientRect().top : null,
      changesTop: changes ? changes.getBoundingClientRect().top : null, hash: location.hash,
      text: document.querySelector('#rank-meta') ? document.querySelector('#rank-meta').innerText.slice(0, 160) : '' };
  });
  chk('stable_formal_11_rows_and_table_first', layout.rows === 11 && layout.rowTop != null && layout.rowTop < 900 &&
      layout.changesTop != null && layout.rowTop < layout.changesTop, JSON.stringify(layout));
  await shot(p, 'rankings-stable-formal-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '稳健榜 Gen105：正式 11 只，主表在变化中心上方' });

  await p.locator('#rank-layers button[data-layer="qualified"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {}); await sleep(300);
  const q = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText.slice(0, 180), hash: location.hash }));
  chk('stable_qualified_layer', q.rows === 11 && /正式入选/.test(q.text), JSON.stringify(q).slice(0, 400));
  await shot(p, 'rankings-stable-qualified-1440.png', { route: '#/rankings?board=bond_stable&layer=qualified', viewport: '1440x900', scenario: '稳健榜全部合格候选 11 只' });

  await p.locator('#rank-layers button[data-layer="violation"]').click();
  await p.waitForFunction(() => location.hash.indexOf('layer=violation') >= 0, null, { timeout: 6000 }).catch(() => {});
  await p.waitForFunction(() => document.querySelectorAll('#rank-body .layer-table tbody tr').length === 2, null, { timeout: 6000 }).catch(() => {});
  await sleep(300);
  const v = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText, hash: location.hash }));
  chk('stable_violation_layer_visible', v.rows === 2 && /持仓超限/.test(v.text) && /017509/.test(v.text) && /超限/.test(v.text),
      JSON.stringify({ rows: v.rows, text: v.text.slice(0, 260) }));
  await shot(p, 'rankings-stable-violation-1440.png', { route: '#/rankings?board=bond_stable&layer=violation', viewport: '1440x900', scenario: '稳健榜持仓超限 3 只（与待核分离）' });

  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr:nth-child(20)', { timeout: 6000 }).catch(() => {}); await sleep(300);
  const pd = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText.slice(0, 320), hash: location.hash }));
  chk('stable_pending_layer_visible', pd.rows === 102 && /持仓待核/.test(pd.text) && /持仓证据不足/.test(pd.text), JSON.stringify(pd).slice(0, 400));
  await shot(p, 'rankings-stable-pending-1440.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '1440x900', scenario: '稳健榜持仓待核 101 只（原因/披露范围/覆盖率）' });

  /* 切换榜单：URL 同步、增强榜 0 只 + 待核 15 只 */
  await p.selectOption('#board-select', 'bond_enhanced');
  await p.waitForFunction(() => location.hash.indexOf('board=bond_enhanced') >= 0, null, { timeout: 6000 }).catch(() => {});
  await p.waitForSelector('#rank-layers button[data-layer="pending"]', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const eb = await p.evaluate(() => ({ hash: location.hash, bar: Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')),
    body: document.querySelector('#rank-body').innerText.slice(0, 260) }));
  chk('board_switch_url_and_enhanced_zero_truthful', /board=bond_enhanced/.test(eb.hash) && !/layer=/.test(eb.hash) &&
      /正式入选 0/.test(eb.bar[0]) && /全部合格候选 0/.test(eb.bar[1]) && /持仓待核 15/.test(eb.bar[2]) && /接近门槛 64/.test(eb.bar[3]), JSON.stringify(eb).slice(0, 500));
  await shot(p, 'rankings-enhanced-formal-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜 Gen105：正式 0 只，分层条给出待核 15 / 接近门槛 64' });

  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr:nth-child(15)', { timeout: 6000 }).catch(() => {}); await sleep(300);
  const ep = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText, hash: location.hash }));
  chk('enhanced_pending_15_and_010803', ep.rows === 15 && /010803/.test(ep.text) && /持仓待核/.test(ep.text), JSON.stringify({ rows: ep.rows, hash: ep.hash }).slice(0, 300));
  await shot(p, 'rankings-enhanced-pending-1440.png', { route: '#/rankings?board=bond_enhanced&layer=pending', viewport: '1440x900', scenario: '增强榜持仓待核 15 只（含 010803 修复后证据）' });

  /* 切回稳健榜：URL 同步，layer 重置 */
  await p.selectOption('#board-select', 'bond_stable');
  await p.waitForFunction(() => location.hash.indexOf('board=bond_stable') >= 0 && location.hash.indexOf('layer=') < 0, null, { timeout: 6000 }).catch(() => {});
  await p.waitForFunction(() => document.querySelectorAll('#rank-body tbody tr').length === 11, null, { timeout: 8000 }).catch(() => {});
  await sleep(300);
  const back = await p.evaluate(() => ({ hash: location.hash, rows: document.querySelectorAll('#rank-body tbody tr').length }));
  chk('board_switch_back_resets_layer', /board=bond_stable/.test(back.hash) && !/layer=/.test(back.hash) && back.rows === 11, JSON.stringify(back));

  /* 报告页与移动端 */
  await go(p, '/report');
  await sleep(600);
  const rtxt = await p.locator('body').innerText();
  chk('report_page_visible_12_6', /fundana-risk-2026\.12\.6|12\.6/.test(rtxt) && /105/.test(rtxt), rtxt.slice(0, 220));
  await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报：Gen105 / 12.6 / 覆盖通过' });

  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_stable&layer=pending');
  await p.waitForSelector('#rank-layers button', { timeout: 8000 }).catch(() => {}); await sleep(600);
  const mob = await p.evaluate(() => ({ overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    bar: document.querySelector('#rank-layers') ? document.querySelector('#rank-layers').innerText.slice(0, 80) : '' }));
  chk('mobile_layer_no_horizontal_overflow', mob.overflow === false && /持仓待核/.test(mob.bar), JSON.stringify(mob));
  await shot(p, 'rankings-mobile-390.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '390x844', scenario: '移动端 390：分层条与表格' });

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = { captured_at: new Date().toISOString(), shots: shots.length, checks: checks.length,
    passed: checks.filter(c => c.pass).length, failed: checks.filter(c => !c.pass), page_errors: errs, checks_list: checks, screenshots: shots };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

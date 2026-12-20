/* Stage 6.37 生产验收：冻结持仓待核、双榜漏斗、分榜变化、筛选时证据。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage637/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {} return j || { error: r.status() }; }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 1200) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(800); }

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const pub = await api(p, '/api/v1/publications/current'); facts.publication = pub.data;
  const stable = await api(p, '/api/v1/rankings/layers?board=bond_stable'); facts.stable = stable.data;
  const enhanced = await api(p, '/api/v1/rankings/layers?board=bond_enhanced'); facts.enhanced = enhanced.data;
  const runId = pub.data && pub.data.run_id;
  const review = await api(p, '/api/v1/review/holdings?run_id=' + encodeURIComponent(runId || '') + '&limit=500'); facts.review = review.data;
  const changesStable = await api(p, '/api/v1/rankings/changes?board=bond_stable'); facts.changesStable = changesStable.data;
  const changesEnhanced = await api(p, '/api/v1/rankings/changes?board=bond_enhanced'); facts.changesEnhanced = changesEnhanced.data;
  const quotes = {}; for (const c of ['008146', '021569', '000032', '003167', '009615']) quotes[c] = await api(p, '/api/v1/funds/' + c + '/cost?amount=10000&holding_days=365');
  facts.quotes = quotes;

  chk('health_1_8_5', health.data && health.data.code_version === '1.8.5', health.data && health.data.code_version);
  chk('publication_present', !!(pub.data && pub.data.generation), pub.data && pub.data.generation);
  const s = stable.data || {}, e = enhanced.data || {}, sc = s.counts || {}, ec = e.counts || {}, sf = s.funnel || {}, ef = e.funnel || {};
  chk('stable_funnel_counts', sf.universe === 5827 && sf.admission_reached === 2195 && sf.admission_passed === 161 && sf.qualified === (sc.formal + sc.dedupe_excluded + sc.qualified_hidden) && sf.formal === sc.formal,
      JSON.stringify({ counts: sc, funnel: sf }));
  chk('enhanced_funnel_counts', ef.universe === 2921 && ef.admission_reached === 894 && ef.admission_passed === 26 && ef.qualified === (ec.formal + ec.dedupe_excluded + ec.qualified_hidden) && ef.formal === ec.formal,
      JSON.stringify({ counts: ec, funnel: ef }));
  chk('stable_dedupe_explained', sc.dedupe_excluded >= 3 && (s.dedupe_excluded || []).every(x => /代表份额|本榜已有/.test(x.reason_text || '')),
      JSON.stringify((s.dedupe_excluded || []).map(x => [x.fcode, x.reason_text])));
  chk('enhanced_no_hidden_bleed', ec.dedupe_excluded === 0 && ec.qualified_hidden === 0 &&
      (changesEnhanced.data && changesEnhanced.data.counts.passed_hidden === 0) &&
      (changesEnhanced.data.passed_hidden || []).every(x => x.board === 'bond_enhanced'),
      JSON.stringify({ counts: ec, changes: changesEnhanced.data && changesEnhanced.data.counts }));
  chk('stable_changes_scoped', changesStable.data && changesStable.data.counts.passed_hidden === (changesStable.data.passed_hidden || []).length &&
      (changesStable.data.passed_hidden || []).every(x => x.board === 'bond_stable'),
      JSON.stringify(changesStable.data && changesStable.data.counts));
  const rv = review.data || {};
  chk('review_frozen_final_only', rv.source === 'frozen' && rv.basis === 'frozen_decision' &&
      rv.total === sc.holdings_pending + ec.holdings_pending && rv.count === rv.total && (rv.items || []).every(x => x.layer_reached === 'L8H' && x.state === 'holdings_unknown') &&
      rv.prefix_outside_final > 0,
      JSON.stringify({ source: rv.source, basis: rv.basis, total: rv.total, count: rv.count, prefix_outside_final: rv.prefix_outside_final, sample: (rv.items || [])[0] }));
  const q146 = quotes['008146'].data || {}, q032 = quotes['000032'].data || {};
  chk('quote_evidence_unchanged', q146.nav_return_pct == null && q032.nav_return_evidence === 'partial', JSON.stringify({ q146: q146.nav_return_pct, q032: q032.nav_return_evidence }));
  const nearStrict = (e.near_miss || []).filter(x => x.strict_passed != null);
  chk('enhanced_near_strict_detail', nearStrict.length > 0 && nearStrict.every(x => x.strict_total === 7 && x.strict_required === 5),
      JSON.stringify(nearStrict.slice(0, 3).map(x => [x.fcode, x.strict_passed, x.strict_required, x.strict_total])));

  await go(p, '/rankings?board=bond_stable');
  await p.waitForSelector('#rank-funnel', { timeout: 10000 }).catch(() => {});
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 }).catch(() => {});
  const stablePage = await p.evaluate(() => ({
    funnel: (document.getElementById('rank-funnel') || {}).innerText || '',
    layerButtons: Array.from(document.querySelectorAll('#rank-layers [data-layer]')).map(x => x.innerText.trim()),
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 500),
    rows: document.querySelectorAll('#rank-body tbody tr').length,
  }));
  chk('ui_stable_funnel', /本榜漏斗/.test(stablePage.funnel) && /5,827/.test(stablePage.funnel) && /待核 \d+/.test(stablePage.funnel), JSON.stringify(stablePage));
  chk('ui_formal_evidence_button', /证据/.test(stablePage.body), stablePage.body.slice(0, 220));
  await shot(p, 'rankings-stable-funnel-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '稳健榜漏斗与冻结折叠原因' });

  const evBtn = p.locator('#rank-body tbody tr button', { hasText: '证据' }).first();
  if (await evBtn.count()) { await evBtn.click(); } else { await p.locator('#rank-body tbody tr td button').first().click().catch(() => {}); }
  await p.waitForSelector('.modal[data-screening-evidence] .modal-head', { timeout: 9000 }).catch(() => {});
  await sleep(900);
  const modal = await p.evaluate(() => {
    const m = document.querySelector('.modal[data-screening-evidence]');
    return m ? { text: m.innerText.slice(0, 1800), hasGroups: /门槛快照/.test(m.innerText), hasHoldings: /持仓证据/.test(m.innerText) } : null;
  });
  chk('ui_evidence_modal_frozen', !!(modal && /筛选时证据/.test(modal.text) && modal.hasGroups && modal.hasHoldings), JSON.stringify(modal));
  await shot(p, 'evidence-modal-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '榜单行打开筛选时证据（门槛快照与持仓约束）' });
  await p.locator('.modal[data-screening-evidence]').click({ position: { x: 5, y: 5 } }).catch(() => {});
  await sleep(250);

  await go(p, '/rankings?board=bond_stable&layer=pending');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 }).catch(() => {});
  await sleep(500);
  const pendingPage = await p.evaluate(() => ({
    meta: (document.getElementById('rank-meta') || {}).innerText || '',
    text: (document.getElementById('rank-body') || {}).innerText.slice(0, 1600),
    rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    reasonOptions: Array.from(document.querySelectorAll('#lf-reason option')).map(x => x.innerText),
  }));
  chk('ui_pending_frozen_constraints', /持仓待核/.test(pendingPage.text) && /单一信用发行人|可转债|前十债券/.test(pendingPage.text) && /上界/.test(pendingPage.text) && pendingPage.reasonOptions.length > 1,
      JSON.stringify({ meta: pendingPage.meta, rows: pendingPage.rows, opts: pendingPage.reasonOptions.slice(0, 6), text: pendingPage.text.slice(0, 700) }));
  await shot(p, 'rankings-stable-pending-1440.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '1440x900', scenario: '稳健榜持仓待核冻结约束上下界与缺项筛选' });

  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body tbody tr', { timeout: 10000 }).catch(() => {});
  await p.waitForSelector('#rank-changes', { timeout: 10000 }).catch(() => {});
  await sleep(500);
  const enhPage = await p.evaluate(() => ({
    changes: (document.getElementById('rank-changes') || {}).innerText.slice(0, 900),
    funnel: (document.getElementById('rank-funnel') || {}).innerText || '',
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 400),
  }));
  chk('ui_enhanced_changes_scoped', /本榜变化/.test(enhPage.changes) && !/合格未展示 3|通过筛选但未进入正式展示的 3/.test(enhPage.changes) && /待核 \d+/.test(enhPage.funnel),
      JSON.stringify(enhPage));
  await shot(p, 'rankings-enhanced-scope-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜本榜变化与漏斗口径' });

  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_stable&layer=pending');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 }).catch(() => {});
  const mobileCards = await p.waitForFunction(() => {
    const h = document.querySelector('.layer-wrap thead');
    return !!h && getComputedStyle(h).display === 'none';
  }, null, { timeout: 4000 }).then(() => true).catch(() => false);
  if (!mobileCards) {
    await p.reload({ waitUntil: 'domcontentloaded' });
    await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 10000 }).catch(() => {});
  }
  await sleep(600);
  const mob = await p.evaluate(() => ({ viewport: innerWidth, scroll: document.documentElement.scrollWidth,
    cards: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    body: (document.getElementById('rank-body') || {}).innerText.slice(0, 900) }));
  chk('mobile_pending_usable', mob.scroll <= mob.viewport + 2 && mob.cards > 0 && /持仓待核/.test(mob.body) && /上界/.test(mob.body), JSON.stringify(mob));
  await shot(p, 'rankings-stable-pending-390.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '390x844', scenario: '移动端持仓待核冻结约束' });

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = { captured_at: new Date().toISOString(), generation: pub.data && pub.data.generation, shots: shots.length,
    checks: checks.length, passed: checks.filter(c => c.pass).length, failed: checks.filter(c => !c.pass), page_errors: errs };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ generation: result.generation, shots: shots.length, checks: checks.length, passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

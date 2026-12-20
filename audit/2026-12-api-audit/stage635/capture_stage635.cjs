/* Stage 6.35 生产验收：报价收益一致、自选当前成本、覆盖文案、窄屏证据入口。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage635/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {} return j || { error: r.status() }; }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 900) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(700); }
function near(a, b, tol) { return a != null && b != null && Math.abs(Number(a) - Number(b)) <= tol; }

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const pub = await api(p, '/api/v1/publications/current'); facts.publication = pub.data;
  const cov = await api(p, '/api/v1/coverage/status'); facts.coverage = cov.data;
  const funds = {}; for (const c of ['003167', '009615', '022842', '010803', '010053']) funds[c] = await api(p, '/api/v1/funds/' + c);
  facts.funds = funds;
  const quotes = {}, cmps = {};
  for (const c of ['003167', '009615', '022842', '010803', '010053']) {
    quotes[c] = await api(p, '/api/v1/funds/' + c + '/cost?amount=10000&holding_days=365');
    cmps[c] = await api(p, '/api/v1/compare?codes=' + c + '&days=365');
  }
  facts.quotes = quotes; facts.compare = cmps;
  const wl = await api(p, '/api/v1/watchlist'); facts.watchlist = wl.data;

  chk('health_1_8_3', health.data && health.data.code_version === '1.8.3', health.data && health.data.code_version);
  chk('publication_present', !!(pub.data && pub.data.generation), pub.data && pub.data.generation);

  // 报价基础收益与详情/对比同口径：同截至日、同 365 天窗口。
  const rbc = ((funds['003167'].data || {}).return_basis_card || {}).periods || [];
  const detail365 = (rbc.find(x => x.period_days === 365) || {}).total_return_pct;
  const q167 = quotes['003167'].data || {}, q615 = quotes['009615'].data || {};
  const c167 = ((cmps['003167'].data || {}).items || [])[0] || {};
  const cmp167 = ((c167.economic || {}).total_return_pct);
  chk('quote_003167_matches_detail_365', near(q167.nav_return_pct, detail365, 1e-4) && near(q167.nav_return_pct, 2.7030, 0.001),
      JSON.stringify({ quote: q167.nav_return_pct, detail: detail365, compare: cmp167, end: q167.nav_return_end_date, basis: q167.nav_return_basis }));
  chk('quote_003167_matches_compare_economic', near(q167.nav_return_pct, cmp167, 1e-3),
      JSON.stringify({ quote: q167.nav_return_pct, compare: cmp167 }));
  chk('quote_009615_matches_detail_365', near(q615.nav_return_pct, 3.2573, 0.001) && q615.nav_return_end_date === '2026-12-18',
      JSON.stringify({ quote: q615.nav_return_pct, end: q615.nav_return_end_date, basis: q615.nav_return_basis }));
  const q053 = quotes['010053'].data || {};
  chk('quote_010053_unknown_purchase_keeps_reason', q053.purchase == null && (q053.reasons || []).includes('purchase_tier_not_found'),
      JSON.stringify({ purchase: q053.purchase, reasons: q053.reasons, nav: q053.nav_return_pct }));

  // 费用页展示基础回报截止日/口径。
  await go(p, '/fund/003167?tab=fees');
  await p.waitForSelector('#cost-result', { timeout: 9000 }).catch(() => {});
  await p.waitForFunction(() => /基础区间回报/.test(document.getElementById('cost-result')?.innerText || ''), null, { timeout: 9000 }).catch(() => {});
  const feeText = await p.locator('#cost-result').innerText().catch(() => '');
  chk('fund_fee_card_shows_basis_and_end', /基础区间回报（费用前）/.test(feeText) && /截至 2026-12-18/.test(feeText) && /单位净值环比 \+ 事件复权/.test(feeText),
      feeText.slice(0, 480));
  await p.locator('#cost-result').scrollIntoViewIfNeeded().catch(() => {});
  await shot(p, 'fund-003167-fees-1440.png', { route: '#/fund/003167?tab=fees', viewport: '1440x900', scenario: '费用情景基础回报与口径' });

  // 自选当前成本与 1 万档拆分。
  await go(p, '/watchlist');
  await p.waitForSelector('#watch-body tbody tr', { timeout: 9000 }).catch(() => {});
  const wlText = await p.locator('#watch-body').innerText().catch(() => '');
  chk('watchlist_uses_current_cost_and_basis', /较上一交易日/.test(wlText) && /持续费/.test(wlText) && /申购费/.test(wlText),
      wlText.slice(0, 460));
  const wlItems = (wl.data || {}).items || [];
  chk('watchlist_api_cost_basis_present', wlItems.length > 0 && wlItems.every(x => x.cost_1y_pct == null ? x.cost_basis === 'purchase_fee_missing' : (x.recurring_fee_pct != null && x.purchase_fee_pct != null)),
      JSON.stringify(wlItems.map(x => ({ code: x.fcode, cost: x.cost_1y_pct, basis: x.cost_basis, rec: x.recurring_fee_pct, buy: x.purchase_fee_pct }))));
  await shot(p, 'watchlist-cost-basis-1440.png', { route: '#/watchlist', viewport: '1440x900', scenario: '自选 1 万档成本与拆分' });

  // 覆盖文案：普通到期证据构成明确分母。
  await go(p, '/report');
  await p.waitForSelector('#daily-report-card', { timeout: 9000 }).catch(() => {});
  const repText = await p.locator('#daily-report-card').innerText().catch(() => '');
  chk('report_ordinary_mix_labeled', /普通到期证据构成/.test(repText) && /分母为普通到期，不等同严格到期/.test(repText) && /严格到期/.test(repText),
      (repText.match(/当前候选覆盖[\s\S]{0,520}/) || [''])[0]);
  await shot(p, 'report-coverage-wording-1440.png', { route: '#/report', viewport: '1440x900', scenario: '覆盖证据分母口径' });

  // 桌面持仓待核：证据入口可见。
  await go(p, '/rankings?board=bond_stable&layer=pending');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 9000 }).catch(() => {});
  const deskPending = await p.locator('#rank-body .layer-table tbody tr').first().innerText();
  chk('desktop_pending_evidence_link', /持仓待核/.test(deskPending) && await p.locator('#rank-body .lt-actions a').count() > 0,
      deskPending.slice(0, 300));
  await shot(p, 'rankings-pending-evidence-1440.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '1440x900', scenario: '桌面持仓待核与证据入口' });

  // 390 窄屏：卡片化后无需横移即可看到缺项、对比和证据。
  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_stable&layer=pending');
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 9000 }).catch(() => {});
  const mob = await p.evaluate(() => {
    const wrap = document.querySelector('.layer-wrap');
    const row = document.querySelector('#rank-body .layer-table tbody tr');
    const actions = row ? row.querySelector('.lt-actions') : null;
    const status = row ? row.querySelector('.lt-status') : null;
    const rect = e => e ? { left: Math.round(e.getBoundingClientRect().left), right: Math.round(e.getBoundingClientRect().right), top: Math.round(e.getBoundingClientRect().top), bottom: Math.round(e.getBoundingClientRect().bottom) } : null;
    return { viewport: innerWidth, pageScroll: document.documentElement.scrollWidth,
      wrapClient: wrap ? wrap.clientWidth : null, wrapScroll: wrap ? wrap.scrollWidth : null,
      actions: rect(actions), status: rect(status), linkCount: row ? row.querySelectorAll('.lt-actions a').length : 0,
      rowText: row ? row.innerText.slice(0, 360) : '' };
  });
  facts.mobile_pending = mob;
  chk('mobile_layer_no_horizontal_scroll', mob.pageScroll <= mob.viewport + 2 && mob.wrapScroll <= mob.wrapClient + 2,
      JSON.stringify({ viewport: mob.viewport, pageScroll: mob.pageScroll, wrapClient: mob.wrapClient, wrapScroll: mob.wrapScroll }));
  chk('mobile_actions_and_status_visible', mob.actions && mob.actions.left >= 0 && mob.actions.right <= mob.viewport &&
      mob.status && mob.status.right <= mob.viewport && /持仓待核/.test(mob.rowText) && mob.linkCount > 0,
      JSON.stringify({ actions: mob.actions, status: mob.status, linkCount: mob.linkCount }));
  await shot(p, 'rankings-pending-mobile-390.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '390x844', scenario: '移动端持仓待核卡片与证据入口' });

  // 直接打开证据：点击首行「证据」进入详情并定位到持仓风险证据卡片。
  const link = p.locator('#rank-body .lt-actions a').first();
  await link.click().catch(() => {});
  await p.waitForSelector('#holdings-evidence-card', { timeout: 9000 }).catch(() => {});
  await sleep(900);
  const ev = await p.evaluate(() => {
    const el = document.getElementById('holdings-evidence-card');
    if (!el) return null;
    const r = el.getBoundingClientRect();
    return { top: Math.round(r.top), bottom: Math.round(r.bottom), inViewport: r.top >= -5 && r.top < innerHeight,
      text: el.innerText.slice(0, 360), hash: location.hash };
  });
  facts.evidence_open = ev;
  chk('mobile_evidence_link_opens_card', !!(ev && ev.inViewport && /持仓风险证据/.test(ev.text) && /focus=holdings/.test(ev.hash)),
      JSON.stringify(ev));
  await shot(p, 'fund-evidence-mobile-390.png', { route: '#/fund/003167?tab=overview&focus=holdings', viewport: '390x844', scenario: '移动端从待核直达持仓风险证据' });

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

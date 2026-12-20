/* Stage 6.36 生产验收：报价缺口/推断口径、冻结榜单输入与当前申购状态、策略契约证据。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage636/deployed');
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

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const pub = await api(p, '/api/v1/publications/current'); facts.publication = pub.data;
  const quotes = {}; for (const c of ['008146', '021569', '000032', '003167', '009615']) quotes[c] = await api(p, '/api/v1/funds/' + c + '/cost?amount=10000&holding_days=365');
  facts.quotes = quotes;
  const enh = await api(p, '/api/v1/rankings?board=bond_enhanced&limit=100'); facts.ranking_enhanced = enh.data;
  const watch = await api(p, '/api/v1/rankings?board=bond_watch&limit=120'); facts.ranking_watch = watch.data;
  const strat = await api(p, '/api/v1/strategy/evidence'); facts.strategy = strat.data;

  chk('health_1_8_4', health.data && health.data.code_version === '1.8.4', health.data && health.data.code_version);
  chk('publication_present', !!(pub.data && pub.data.generation), pub.data && pub.data.generation);
  const q146 = quotes['008146'].data || {}, q569 = quotes['021569'].data || {}, q032 = quotes['000032'].data || {};
  chk('quote_gap_146_569_unavailable', q146.nav_return_pct == null && (q146.reasons || []).includes('nav_return_window_unavailable') &&
      q569.nav_return_pct == null && (q569.reasons || []).includes('nav_return_window_unavailable'),
      JSON.stringify({ q146: [q146.nav_return_pct, q146.reasons], q569: [q569.nav_return_pct, q569.reasons] }));
  chk('quote_000032_partial_not_confirmed', q032.nav_return_pct != null && q032.nav_return_evidence === 'partial' &&
      (q032.reasons || []).some(x => x.startsWith('nav_return_distribution_inferred:')),
      JSON.stringify({ nav: q032.nav_return_pct, evidence: q032.nav_return_evidence, reasons: q032.reasons }));
  const enhRows = enh.data || [];
  const f010 = enhRows.find(x => x.fcode === '010803') || {}, f003 = enhRows.find(x => x.fcode === '003167') || {};
  chk('ranking_enhanced_frozen_tenure', f010.manager_tenure_min_days === 797 && f003.manager_tenure_min_days === 598,
      JSON.stringify({ f010: [f010.manager_tenure_min_days, f010.asset_scale_billion], f003: [f003.manager_tenure_min_days, f003.asset_scale_billion] }));
  chk('ranking_buyable_frozen_and_current_separate', f010.buyable_label === '限大额' && f010.buyable_source === 'frozen_input' &&
      f010.current_buyable_label === '可申购', JSON.stringify({ label: f010.buyable_label, source: f010.buyable_source, current: f010.current_buyable_label, as_of: f010.buyable_as_of }));
  const w469 = (watch.data || []).find(x => x.fcode === '000469') || {};
  chk('ranking_watch_frozen_scale', w469.asset_scale_billion === 31.13 && w469.buyable_label === '暂停申购',
      JSON.stringify({ scale: w469.asset_scale_billion, label: w469.buyable_label, source: w469.buyable_source }));
  chk('strategy_current_contract_scope', strat.data && strat.data.evidence_level === 'LEVEL_1_RESEARCH' &&
      strat.data.research && strat.data.research.matured_cohorts === 0 && strat.data.research.all_matured_cohorts >= 13 &&
      strat.data.research.matured_scope === 'formula_contract', JSON.stringify(strat.data && { level: strat.data.evidence_level, research: strat.data.research }));

  await go(p, '/fund/008146?tab=fees');
  await p.waitForSelector('#cost-result', { timeout: 9000 }).catch(() => {});
  await p.waitForFunction(() => /持有窗口内没有可用收益/.test(document.getElementById('cost-result')?.innerText || ''), null, { timeout: 9000 }).catch(() => {});
  const feeText = await p.locator('#cost-result').innerText().catch(() => '');
  chk('fee_card_shows_gap_reason', /基础区间回报（费用前）/.test(feeText) && /持有窗口内没有可用收益/.test(feeText) && /—/.test(feeText),
      feeText.slice(0, 520));
  await p.locator('#cost-result').scrollIntoViewIfNeeded().catch(() => {});
  await shot(p, 'fund-008146-fees-1440.png', { route: '#/fund/008146?tab=fees', viewport: '1440x900', scenario: '报价缺口窗口不出数与原因' });

  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body tbody tr', { timeout: 9000 }).catch(() => {});
  const buyTitle = await p.evaluate(() => {
    const tr = Array.from(document.querySelectorAll('#rank-body tbody tr')).find(x => /010803/.test(x.innerText));
    if (!tr) return null;
    const el = Array.from(tr.querySelectorAll('[title]')).find(x => /限大额|可申购/.test(x.textContent));
    return { text: el ? el.textContent.trim() : null, title: el ? el.getAttribute('title') : null, row: tr.innerText.slice(0, 260) };
  });
  chk('ui_enhanced_buyable_frozen_title', !!(buyTitle && /限大额/.test(buyTitle.text || '') && /筛选快照日 2026-12-18/.test(buyTitle.title || '') &&
      /当前 可申购/.test(buyTitle.title || '')), JSON.stringify(buyTitle));
  await shot(p, 'rankings-enhanced-frozen-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜冻结申购状态与当前状态' });

  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-body tbody tr', { timeout: 9000 }).catch(() => {});
  const mob = await p.evaluate(() => ({ viewport: innerWidth, scroll: document.documentElement.scrollWidth, cards: document.querySelectorAll('#rank-body .rc').length, body: document.querySelector('#rank-body').innerText.slice(0, 220) }));
  chk('mobile_enhanced_usable', mob.scroll <= mob.viewport + 2 && mob.cards === 2 && /010803/.test(mob.body), JSON.stringify(mob));
  await shot(p, 'rankings-enhanced-mobile-390.png', { route: '#/rankings?board=bond_enhanced', viewport: '390x844', scenario: '移动端增强榜冻结字段' });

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

/* Stage 6.32 生产验收：报告证据、全量持仓修复、研究候选与筛选漏斗。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage632/deployed');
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
  const funds = {};
  for (const c of ['010803', '003167', '017509', '006934']) funds[c] = await api(p, '/api/v1/funds/' + c);
  facts.funds = funds;
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep.data && rep.data.report;
  const rk = await api(p, '/api/v1/rankings?board=bond_stable'); facts.rankings_stable = rk.meta || {};

  chk('health_1_7_0', health.data && health.data.code_version === '1.7.0', health.data && health.data.code_version);
  const L = layers.bond_stable.data || {}, E = layers.bond_enhanced.data || {};
  const cL = L.counts || {}, cE = E.counts || {};
  chk('layers_consistent', cL.formal === (L.formal || []).length && cL.qualified === (L.qualified || []).length &&
      cL.holdings_pending === (L.holdings_pending || []).length && cL.holdings_violation === (L.holdings_violation || []).length &&
      cL.near_miss === (L.near_miss || []).length && cE.formal === (E.formal || []).length &&
      cE.holdings_pending === (E.holdings_pending || []).length,
      JSON.stringify({ stable: cL, enhanced: cE, gen: L.generation }));
  chk('funnel_present', L.funnel && E.funnel && (L.funnel.admission_reached || 0) > 0 &&
      (E.funnel.admission_reached || 0) > 0 && (E.funnel.admission_failed || 0) > 0,
      JSON.stringify({ stable: L.funnel, enhanced: E.funnel }));
  chk('research_candidates_present', (cL.research_candidates || 0) === (L.research_candidates || []).length &&
      (L.research_candidates || []).length >= cL.formal && (L.research_candidates || []).every(x => x.research_only === true),
      JSON.stringify({ stable: cL.research_candidates, enhanced: cE.research_candidates }));
  chk('report_evidence_010803', !!(funds['010803'].data && funds['010803'].data.holdings_evidence &&
      ((funds['010803'].data.holdings_evidence.constraint_evidence || {}).report_evidence)),
      JSON.stringify((funds['010803'].data && funds['010803'].data.holdings_evidence || {}).constraint_evidence));
  chk('report_evidence_003167', !!(funds['003167'].data && funds['003167'].data.holdings_evidence &&
      ((funds['003167'].data.holdings_evidence.constraint_evidence || {}).report_evidence)),
      JSON.stringify((funds['003167'].data && funds['003167'].data.holdings_evidence || {}).constraint_evidence));

  await go(p, '/rankings?board=bond_stable');
  await p.waitForSelector('#rank-layers button[data-layer="qualified"]', { timeout: 8000 }).catch(() => {});
  await p.waitForSelector('#rank-body table tbody tr', { timeout: 8000 }).catch(() => {});
  const stableBar = await p.evaluate(() => Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')));
  chk('stable_research_layer_button', stableBar.some(x => /研究候选/.test(x)) && stableBar.some(x => /正式入选/.test(x)), JSON.stringify(stableBar));
  const layout = await p.evaluate(() => { const r = document.querySelector('#rank-body tbody tr'), c = document.getElementById('rank-changes');
    return { rows: document.querySelectorAll('#rank-body tbody tr').length, rowTop: r ? r.getBoundingClientRect().top : null,
      changesTop: c ? c.getBoundingClientRect().top : null }; });
  chk('stable_formal_table_first', layout.rows === cL.formal && layout.rowTop != null && layout.rowTop < 900 &&
      layout.changesTop != null && layout.rowTop < layout.changesTop, JSON.stringify(layout));
  await shot(p, 'rankings-stable-formal-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '稳健榜：正式榜与筛选分层' });

  await p.locator('#rank-layers button[data-layer="research"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {}); await sleep(300);
  const resLayer = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    meta: document.querySelector('#rank-meta').innerText.slice(0, 160), text: document.querySelector('#rank-body').innerText.slice(0, 200), hash: location.hash }));
  chk('stable_research_layer', /研究候选/.test(resLayer.text) && /共 /.test(resLayer.meta) && /layer=research/.test(resLayer.hash), JSON.stringify(resLayer).slice(0, 400));
  await shot(p, 'rankings-stable-research-1440.png', { route: '#/rankings?board=bond_stable&layer=research', viewport: '1440x900', scenario: '稳健榜研究候选（含合格与持仓待核）' });

  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {}); await sleep(300);
  await p.fill('#q', '016210');
  await p.locator('button:has-text("筛选")').first().click();
  await p.waitForFunction(() => document.querySelectorAll('#rank-body .layer-table tbody tr').length === 1 &&
    document.querySelector('#rank-body').innerText.indexOf('016210') >= 0, null, { timeout: 6000 }).catch(() => {});
  await sleep(300);
  const filtered = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText.slice(0, 240) }));
  chk('layer_search_filters_rows', filtered.rows === 1 && /016210/.test(filtered.text), JSON.stringify(filtered).slice(0, 300));
  await shot(p, 'rankings-stable-pending-search-1440.png', { route: '#/rankings?board=bond_stable&layer=pending&q=016210', viewport: '1440x900', scenario: '分层搜索 016210 生效（1 行）' });

  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-layers button[data-layer="pending"]', { timeout: 8000 }).catch(() => {});
  await sleep(700);
  const enh = await p.evaluate(() => ({ bar: Array.from(document.querySelectorAll('#rank-layers button')).map(b => b.innerText.replace(/\s+/g, ' ')),
    rows: document.querySelectorAll('#rank-body tbody tr').length, body: document.querySelector('#rank-body').innerText.slice(0, 900) }));
  chk('enhanced_formal_or_explainer_truthful',
      (cE.formal > 0 && enh.rows === cE.formal && /010803/.test(enh.body)) ||
      (cE.formal === 0 && /进入增强准入/.test(enh.body) && !/418/.test(enh.body) && !/全部至少差 1 项/.test(enh.body)),
      JSON.stringify({ formal: cE.formal, bar: enh.bar, body: enh.body.slice(0, 450) }));
  await shot(p, 'rankings-enhanced-formal-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜正式成员与筛选分层' });

  await p.locator('#rank-layers button[data-layer="pending"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 6000 }).catch(() => {}); await sleep(300);
  const ep = await p.evaluate(() => ({ rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length,
    text: document.querySelector('#rank-body').innerText.slice(0, 240), hash: location.hash }));
  chk('enhanced_pending_layer', ep.rows === cE.holdings_pending && /006207|006208/.test(ep.text) && /持仓待核/.test(ep.text),
      JSON.stringify(ep).slice(0, 300));
  await shot(p, 'rankings-enhanced-pending-1440.png', { route: '#/rankings?board=bond_enhanced&layer=pending', viewport: '1440x900', scenario: '增强榜持仓待核' });

  await go(p, '/fund/010803');
  await p.waitForSelector('#holdings-evidence-card', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const ftext = await p.locator('body').innerText();
  chk('fund_010803_evidence_card', /持仓风险证据/.test(ftext) && /定期报告证据/.test(ftext), ftext.slice(0, 400));
  await shot(p, 'fund-010803-evidence-1440.png', { route: '#/fund/010803', viewport: '1440x900', scenario: '010803 持仓风险证据与定期报告分类证据' });

  await go(p, '/report');
  await sleep(500);
  const rtext = await p.locator('body').innerText();
  const rmd = await api(p, '/api/v1/report/daily?format=md');
  const rmdText = typeof rmd === 'string' ? rmd : JSON.stringify(rmd);
  const mix = ((facts.report || {}).facts || {}).coverage ? facts.report.facts.coverage.due_evidence_mix : null;
  chk('report_page_visible', /日报|数据.*报告|正式榜单/.test(rtext) && /generation\s*109/.test(rtext), rtext.slice(0, 220));
  chk('report_due_evidence_mix_visible', !!mix && mix.proven > 0 &&
      /证据构成/.test(rtext) && /已验证\s*7,785/.test(rtext) && /缺行\s*144/.test(rtext) &&
      new RegExp('已验证\\s*' + mix.proven).test(rmdText) && new RegExp('缺行\\s*' + mix.missing).test(rmdText),
      JSON.stringify({ mix, snippet: (rtext.match(/证据构成[^\n]{0,90}/) || [''])[0],
        md_snippet: (rmdText.match(/证据构成[^\n]{0,90}/) || [''])[0] }));
  await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报与覆盖证据' });

  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_stable&layer=research');
  await p.waitForSelector('#rank-layers button', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const mob = await p.evaluate(() => ({ overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    bar: document.querySelector('#rank-layers') ? document.querySelector('#rank-layers').innerText.slice(0, 100) : '' }));
  chk('mobile_no_overflow', mob.overflow === false && /研究候选/.test(mob.bar), JSON.stringify(mob));
  await shot(p, 'rankings-mobile-390.png', { route: '#/rankings?board=bond_stable&layer=research', viewport: '390x844', scenario: '移动端 390 研究候选分层' });

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = { captured_at: new Date().toISOString(), shots: shots.length, checks: checks.length,
    passed: checks.filter(c => c.pass).length, failed: checks.filter(c => !c.pass), page_errors: errs };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

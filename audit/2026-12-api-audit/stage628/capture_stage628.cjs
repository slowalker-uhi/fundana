const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage628/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); return await r.json(); }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 700) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(600); }
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const cmp = await api(p, '/api/v1/compare?codes=161626,720002,159110&days=365'); facts.compare = cmp;
  const changes = await api(p, '/api/v1/rankings/changes'); facts.changes = changes;
  const wl = await api(p, '/api/v1/watchlist'); facts.watchlist = wl;
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep;
  chk('health_1_3_0', health.data && health.data.code_version === '1.3.0', health.data && health.data.code_version);
  const vals = (cmp.data.items || []).map(x => x.economic && x.economic.total_return_pct);
  chk('unstable_acc_161626_fixed', Math.abs(vals[0] - (-2.65974)) < 0.08, JSON.stringify(vals));
  chk('unstable_acc_720002_fixed', Math.abs(vals[1] - (-14.50475)) < 0.08, JSON.stringify(vals));
  chk('etf_159110_dividend_fixed', Math.abs(vals[2] - 2.4651) < 0.05, JSON.stringify(vals));
  const c = (changes.data || {}).counts || {};
  chk('changes_counts', c.formal === 4 && c.returned === 2 && c.exited === 7 && c.passed_hidden >= 9, JSON.stringify(c));
  const exited = ((changes.data || {}).changes || []).filter(x => x.change === 'exited');
  chk('exit_reason_explains_quota', exited.some(x => x.fcode === '008875' && /配额/.test(x.reason_text || '')), JSON.stringify(exited.slice(0, 3)));
  chk('watchlist_has_change_and_fast', Array.isArray(wl.data.items) && wl.data.items.length === 5 && wl.data.items.some(x => x.ranking_change), JSON.stringify(wl.data.items.map(x => [x.fcode, x.ranking_change])));
  const rf = ((rep.data || {}).report || {}).facts || {};
  chk('report_context_bound', rf.coverage && rf.coverage.qualified === true && rf.current_metric_date === '2026-12-15' && rf.current_metric_count > 6000, JSON.stringify({ coverage: rf.coverage, metric: [rf.current_metric_date, rf.current_metric_count] }));

  await go(p, '/overview'); await shot(p, 'overview-1440.png', { route: '#/overview', viewport: '1440x900', scenario: 'v1.3.0 今日研究摘要工作台' });
  const otext = await p.locator('body').innerText();
  chk('overview_workbench_visible', /今日研究摘要/.test(otext) && /重新入榜/.test(otext) && /我的自选动态/.test(otext), otext.slice(0, 900));
  await go(p, '/rankings');
  await p.waitForSelector('#rank-changes table', { timeout: 8000 }).catch(() => {});
  await shot(p, 'rankings-changes-1440.png', { route: '#/rankings', viewport: '1440x900', scenario: '本期榜单变化与退出原因' });
  const rtext = await p.locator('#rank-changes').innerText();
  chk('rankings_change_center_visible', /本期榜单变化/.test(rtext) && /重新入榜/.test(rtext) && /配额/.test(rtext), rtext.slice(0, 800));
  await go(p, '/compare?codes=161626,720002,159110&days=365');
  await p.waitForSelector('#cmp-svg path', { timeout: 10000 }).catch(() => {});
  await shot(p, 'compare-fixed-1440.png', { route: '#/compare?codes=161626,720002,159110&days=365', viewport: '1440x900', scenario: '异常累计净值与 ETF 分红修复' });
  await go(p, '/watchlist');
  /* 只统计一次全新文档加载：SPA 会话中 overview 也读自选（变化摘要），不能算自选页重复请求。 */
  await p.reload({ waitUntil: 'domcontentloaded' });
  const loaded = await p.waitForFunction(() => { const b = document.querySelector('#watch-body'); return b && !/加载中/.test(b.innerText) && b.querySelectorAll('tbody tr').length === 5; }, null, { timeout: 8000 }).then(() => true).catch(() => false);
  await shot(p, 'watchlist-1440.png', { route: '#/watchlist', viewport: '1440x900', scenario: '自选变化列、快速筛选与加载完成' });
  const wtext = await p.locator('body').innerText();
  chk('watchlist_loaded_and_enhanced', loaded && /本期有变化/.test(wtext) && /本期榜单/.test(wtext) && !/加载中/.test((await p.locator('#watch-body').innerText())), (await p.locator('#watch-body').innerText()).slice(0, 550));
  const wtime = await p.evaluate(() => performance.getEntriesByType('resource').filter(x => x.name.includes('/api/v1/watchlist')).map(x => Math.round(x.duration)));
  chk('watchlist_no_duplicate_request', wtime.length === 1, JSON.stringify(wtime));
  await go(p, '/report'); await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报上下文与指标修正' });
  const reportText = await p.locator('body').innerText();
  chk('report_ui_consistent', !/本轮未刷新/.test(reportText) && /2026-12-15/.test(reportText), reportText.slice(0, 780));

  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const m = await mctx.newPage(); m.on('pageerror', e => errs.push(e.message));
  await go(m, '/overview'); await shot(m, 'overview-mobile-390.png', { route: '#/overview', viewport: '390x844', scenario: '移动端研究摘要' });
  chk('mobile_overview_no_overflow', !(await m.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)));
  await go(m, '/rankings'); await p.waitForTimeout(200); await shot(m, 'rankings-mobile-390.png', { route: '#/rankings', viewport: '390x844', scenario: '移动端榜单与变化' });
  const css = await m.evaluate(() => { const c = document.querySelector('#rank-body .rank-cards .rc'); return c ? { border: getComputedStyle(c).borderStyle, radius: getComputedStyle(c).borderRadius, metrics: c.querySelectorAll('.rc-metrics > div').length } : null; });
  chk('mobile_cards_still_work', css && css.border === 'solid' && css.metrics >= 2, JSON.stringify(css));
  chk('no_page_errors', errs.length === 0, errs.join('; '));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ stage: 'Stage 6.28', captured_at: new Date().toISOString(), version: health.data && health.data.code_version, screenshots: shots }, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, failed: checks.filter(x => !x.pass), errors: errs }, null, 2));
  await browser.close(); process.exit(checks.every(x => x.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

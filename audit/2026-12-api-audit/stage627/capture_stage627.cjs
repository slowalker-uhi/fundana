const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage627/deployed');
fs.mkdirSync(path.join(OUT, 'downloads'), { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); return await r.json(); }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 500) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) {
  await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' });
  await p.waitForLoadState('networkidle').catch(() => {}); await sleep(1000);
}
(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));
  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const cmp = await api(p, '/api/v1/compare?codes=472007,013492&days=365'); facts.compare = cmp;
  const cmp3 = await api(p, '/api/v1/compare?codes=472007,013492,013835&days=365'); facts.compareInvalid = cmp3;
  const f472 = await api(p, '/api/v1/funds/472007'); facts.fund472 = { formal_member: f472.data.formal_member, style: f472.data.style, formal_boards: f472.data.formal_boards };
  const f265 = await api(p, '/api/v1/funds/013265'); facts.fund265 = { formal_member: f265.data.formal_member, formal_boards: f265.data.formal_boards, published_boards: f265.data.published_boards };
  const peer = await api(p, '/api/v1/funds/472007/peer'); facts.peer = peer;
  const cov = await api(p, '/api/v1/coverage/status'); facts.coverage = cov;
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep;
  chk('health_version', health.data && health.data.code_version === '1.2.0', health.data && health.data.code_version);
  const items = (cmp.data && cmp.data.items) || [];
  chk('compare_472007_reference', Math.abs((items[0] || {}).economic.total_return_pct - 3.055898) < 0.001, JSON.stringify((items[0] || {}).economic));
  chk('compare_013492_reference', Math.abs((items[1] || {}).economic.total_return_pct - 1.973265) < 0.001, JSON.stringify((items[1] || {}).economic));
  const bad = (cmp3.data.items || [])[2] || {};
  chk('invalid_fund_does_not_drag_window', cmp3.data.end === '2026-12-15' && bad.economic && bad.economic.valid === false, JSON.stringify({ end: cmp3.data.end, bad: bad.economic }));
  chk('formal_member_only_formal_board', f265.data.formal_member === false && Array.isArray(f265.data.formal_boards) && f265.data.formal_boards.length === 0 && f472.data.formal_member === true, JSON.stringify({ f265: facts.fund265, f472: facts.fund472 }));
  chk('policy_bond_style_rate', f472.data.style && f472.data.style.style_code === 'bond_rate', JSON.stringify(f472.data.style));
  chk('peer_same_cutoff', peer.data && peer.data.as_of === '2026-12-15' && peer.data.basis === 'raw_ratios_same_end_date', JSON.stringify({ as_of: peer.data && peer.data.as_of, n: peer.data && peer.data.n_peers }));

  await go(p, '/overview'); await shot(p, 'overview-1440.png', { route: '#/overview', viewport: '1440x900', scenario: 'v1.2.0 概览' });
  chk('overview_overflow_1440', !(await p.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)));
  await go(p, '/rankings'); await shot(p, 'rankings-1440.png', { route: '#/rankings', viewport: '1440x900', scenario: '榜单' });
  await go(p, '/compare?codes=472007,013492&days=365');
  await p.waitForFunction(() => document.querySelector('#cmp-svg path'), null, { timeout: 15000 }).catch(() => {});
  const cmpText = await p.locator('body').innerText();
  await shot(p, 'compare-1y-1440.png', { route: '#/compare?codes=472007,013492&days=365', viewport: '1440x900', scenario: '1年精确经济收益与真实日期轴' });
  const actualGapDates = (((cmp.data.items || [])[0] || {}).economic.points || []).filter(p => p.missing_trade_days > 0).map(p => p.date);
  chk('compare_real_gap_only_after_holiday_rule', /1 处缺口断开/.test(cmpText) && /3\.06%/.test(cmpText) && /1\.97%/.test(cmpText) && actualGapDates.length === 1 && actualGapDates[0] === '2026-11-18', JSON.stringify({ actualGapDates, text: cmpText.slice(0, 420) }));
  await go(p, '/compare?codes=472007,013492&days=90'); await shot(p, 'compare-3m-1440.png', { route: '#/compare?codes=472007,013492&days=90', viewport: '1440x900', scenario: '3月对比' });
  await go(p, '/fund/472007'); await shot(p, 'detail-472007-1440.png', { route: '#/fund/472007', viewport: '1440x900', scenario: '利率债正确分类与经济收益' });
  const dtext = await p.locator('body').innerText();
  chk('detail_472007_rate_label', /利率债/.test(dtext) && !/信用债/.test(dtext.slice(0, 1800)), dtext.slice(0, 700));
  await go(p, '/fund/008875'); await shot(p, 'detail-008875-1440.png', { route: '#/fund/008875', viewport: '1440x900', scenario: '正式成员详情' });
  await go(p, '/watchlist'); await shot(p, 'watchlist-1440.png', { route: '#/watchlist', viewport: '1440x900', scenario: '自选工作台' });
  await go(p, '/report'); await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '每日报告' });

  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const m = await mctx.newPage(); m.on('pageerror', e => errs.push(e.message));
  await go(m, '/rankings');
  const css = await m.evaluate(() => { const c = document.querySelector('#rank-body .rank-cards .rc'); if (!c) return null; const s = getComputedStyle(c); const top = c.querySelector('.rc-top'); return { border: s.borderStyle, radius: s.borderRadius, display: top && getComputedStyle(top).display, metrics: c.querySelectorAll('.rc-metrics > div').length, scroll: document.documentElement.scrollWidth - innerWidth }; });
  await shot(m, 'rankings-mobile-390.png', { route: '#/rankings', viewport: '390x844', scenario: '移动端卡片样式恢复' });
  chk('mobile_card_styles_applied', css && css.border === 'solid' && css.radius !== '0px' && css.metrics >= 2 && css.scroll <= 1, JSON.stringify(css));
  await go(m, '/overview'); await shot(m, 'overview-mobile-390.png', { route: '#/overview', viewport: '390x844', scenario: '移动端概览' });
  await go(m, '/compare?codes=472007,013492&days=365'); await shot(m, 'compare-mobile-390.png', { route: '#/compare?codes=472007,013492&days=365', viewport: '390x844', scenario: '移动端对比' });
  chk('mobile_compare_no_overflow', !(await m.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)));
  await m.setViewportSize({ width: 360, height: 800 }); await go(m, '/rankings'); await shot(m, 'rankings-mobile-360.png', { route: '#/rankings', viewport: '360x800', scenario: '360px 榜单卡片' });
  chk('mobile_360_no_overflow', !(await m.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)));
  chk('no_page_errors', errs.length === 0, errs.join('; '));

  const meta = { stage: 'Stage 6.27', captured_at: new Date().toISOString(), base: BASE, version: health.data && health.data.code_version };
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify(Object.assign(meta, { screenshots: shots }), null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, failed: checks.filter(c => !c.pass), errors: errs }, null, 2));
  await browser.close();
  process.exit(checks.every(c => c.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

/* Stage 6.29 生产验收：真实数据 + 实际点击/筛选/刷新 + 截图。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage629/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); return await r.json(); }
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
  const f010803 = await api(p, '/api/v1/funds/010803');
  const f472007 = await api(p, '/api/v1/funds/472007');
  const f161626 = await api(p, '/api/v1/funds/161626');
  const f008875 = await api(p, '/api/v1/funds/008875');
  const f013835 = await api(p, '/api/v1/funds/013835');
  const compare = await api(p, '/api/v1/compare?codes=161626,720002,159110&days=365');
  const changes = await api(p, '/api/v1/rankings/changes');
  const watchRank = await api(p, '/api/v1/rankings?board=bond_watch&sort=ret_1y&order=desc&limit=200');
  const watchCsv = await apiText(p, '/api/v1/rankings?board=bond_watch&sort=ret_1y&order=desc&fmt=csv');
  const wl = await api(p, '/api/v1/watchlist');
  const wlCsv = {};
  for (const q of ['', 'changed', 'formal', 'unavailable']) {
    wlCsv[q || 'all'] = csvRows(await apiText(p, '/api/v1/watchlist?fmt=csv' + (q ? '&quick=' + q : '')));
  }
  const rep = await api(p, '/api/v1/report/daily');
  facts.compare = compare; facts.changes = changes; facts.watchlist_csv = wlCsv;
  facts.fund_010803 = f010803; facts.fund_161626 = f161626;
  facts.watch_rank_top = (watchRank.data || []).slice(0, 5).map(x => [x.fcode, x.ret_1y_pct, x.metric_state]);
  facts.report = rep;

  chk('health_1_4_0', health.data && health.data.code_version === '1.4.0', health.data && health.data.code_version);

  const met = (d, days) => ((d.data || {}).metrics || []).find(m => m.period_days === days) || {};
  const card = (d) => (d.data || {}).return_basis_card || {};
  const cardP = (d, days) => (card(d).periods || []).find(x => x.period_days === days) || {};
  chk('010803_3y_5y_fixed', Math.abs(met(f010803, 1095).total_return_pct - 10.016401) < 0.01 &&
      Math.abs(met(f010803, 1825).total_return_pct - 16.041737) < 0.01,
      JSON.stringify([met(f010803, 1095).total_return_pct, met(f010803, 1825).total_return_pct]));
  chk('472007_5y_fixed', Math.abs(met(f472007, 1825).total_return_pct - 17.248167) < 0.01, met(f472007, 1825).total_return_pct);
  chk('008875_3y_5y_fixed', Math.abs(met(f008875, 1095).total_return_pct - 10.003309) < 0.01 &&
      Math.abs(met(f008875, 1825).total_return_pct - 15.942084) < 0.01,
      JSON.stringify([met(f008875, 1095).total_return_pct, met(f008875, 1825).total_return_pct]));
  chk('161626_still_degraded', Math.abs(met(f161626, 365).total_return_pct - (-2.65974)) < 0.02 &&
      cardP(f161626, 365).status_label === '降级', JSON.stringify([met(f161626, 365).total_return_pct, cardP(f161626, 365).status_label]));
  chk('013835_unconfirmed_no_value', met(f013835, 1825).total_return_pct == null && cardP(f013835, 1825).status_label === '不出数',
      JSON.stringify([met(f013835, 1825).total_return_pct, cardP(f013835, 1825).status_label]));
  chk('evidence_card_present', (card(f010803).periods || []).length >= 3 && Array.isArray(card(f010803).events) &&
      !!card(f010803).gap_summary, JSON.stringify({ periods: (card(f010803).periods || []).length, events: (card(f010803).events || []).length, gaps: card(f010803).gap_summary }));
  const cmpVals = (compare.data.items || []).map(x => x.economic && x.economic.total_return_pct);
  chk('compare_unchanged', Math.abs(cmpVals[0] + 2.65974) < 0.08 && Math.abs(cmpVals[1] + 14.50475) < 0.08 && Math.abs(cmpVals[2] - 2.4651) < 0.05, JSON.stringify(cmpVals));

  /* 榜单排序：展示值与顺序一致 */
  const wr = (watchRank.data || []).filter(x => x.ret_1y_pct != null).map(x => [x.fcode, x.ret_1y_pct]);
  const reversals = wr.filter((x, i) => i > 0 && wr[i - 1][1] < x[1]);
  chk('watch_board_sort_monotonic', reversals.length === 0 && wr[0] && wr[0][0] === '000465',
      JSON.stringify({ top: wr.slice(0, 3), reversals: reversals.slice(0, 3) }));
  const csvLines = watchCsv.replace(/^\uFEFF/, '').trim().split(/\r?\n/);
  chk('watch_board_csv_first_is_000465', /000465/.test(csvLines[1] || ''), (csvLines[1] || '').slice(0, 120));

  /* 自选快捷筛选 CSV 与页面一致 */
  chk('watchlist_csv_quick_counts', wlCsv.all === 5 && wlCsv.changed === 1 && wlCsv.formal === 1 && wlCsv.unavailable === 1, JSON.stringify(wlCsv));

  /* 日报：真实运行身份与有效指标计数 */
  const rf = ((rep.data || {}).report || {}).facts || {};
  const mc = rf.current_metric_counts || {};
  const rrun = rf.run || {};
  chk('report_metric_counts_breakdown', mc.record_count != null && mc.any_period_count != null &&
      mc.one_year_count != null && mc.one_year_as_of_count != null && mc.one_year_as_of_count < mc.record_count,
      JSON.stringify({ counts: mc, contract: rf.metric_contract }));
  chk('report_daily_identity', !!rrun.daily_run_id && !/report_fix/.test(String(rrun.daily_run_id || '')),
      JSON.stringify({ daily_run_id: rrun.daily_run_id, report_run_key: rrun.report_run_key }));

  /* ── 首页 → 榜单变化直达（真实点击）─────────────────────── */
  await go(p, '/overview');
  await shot(p, 'overview-1440.png', { route: '#/overview', viewport: '1440x900', scenario: 'v1.4.0 首页研究摘要（入口带筛选）' });
  const exitLink = p.locator('a[href="#/rankings?change=exited"]').first();
  chk('overview_has_filtered_links', await exitLink.count() > 0 && await p.locator('a[href="#/rankings?change=hidden"]').count() > 0);
  await exitLink.click();
  await p.waitForSelector('#rank-changes details[open] tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(400);
  const exitView = await p.evaluate(() => ({
    hash: location.hash,
    rows: document.querySelectorAll('#rank-changes details[open] tbody tr').length,
    text: (document.querySelector('#rank-changes') || {}).innerText || '',
    active: (document.querySelector('#rank-changes .change-tabs button.primary') || {}).innerText || '',
  }));
  chk('overview_exit_link_opens_filtered_changes', /change=exited/.test(exitView.hash) && exitView.rows === 7 &&
      /本期退出 7/.test(exitView.active) && /配额/.test(exitView.text), JSON.stringify(exitView).slice(0, 600));
  await shot(p, 'rankings-exited-1440.png', { route: '#/rankings?change=exited', viewport: '1440x900', scenario: '点击首页「本期退出」后自动筛选并展开 7 只退出原因' });

  await go(p, '/overview');
  await p.locator('a[href="#/rankings?change=hidden"]').first().click();
  await p.waitForSelector('#rank-changes details[open] tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(400);
  const hiddenView = await p.evaluate(() => ({
    hash: location.hash,
    rows: document.querySelectorAll('#rank-changes details[open] tbody tr').length,
    text: (document.querySelector('#rank-changes') || {}).innerText || '',
  }));
  chk('overview_hidden_link_opens_hidden_list', /change=hidden/.test(hiddenView.hash) && hiddenView.rows === 13 &&
      /未进入正式展示/.test(hiddenView.text), JSON.stringify(hiddenView).slice(0, 500));

  /* 榜单变化中心：操作列 + 分类按钮 */
  await go(p, '/rankings?board=bond_watch&sort=ret_1y&order=desc');
  await p.waitForSelector('#rank-body .rc-name, #rank-body table tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(300);
  const rankView = await p.evaluate(() => {
    const names = Array.from(document.querySelectorAll('#rank-body .rc-name, #rank-body table tbody tr a')).slice(0, 2).map(a => [a.textContent.trim(), a.getAttribute('href')]);
    const firstCard = document.querySelector('#rank-body .rank-cards .rc');
    const firstRow = document.querySelector('#rank-body table tbody tr');
    const firstText = ((firstRow || firstCard || {}).innerText || '').replace(/\s+/g, ' ').slice(0, 140);
    return { names, firstText, hash: location.hash };
  });
  chk('watch_board_sorted_by_displayed_value', /000465/.test(rankView.firstText || '') && /8\.81%/.test(rankView.firstText || ''),
      JSON.stringify(rankView).slice(0, 400));
  await shot(p, 'rankings-watch-sort-1440.png', { route: '#/rankings?board=bond_watch&sort=ret_1y&order=desc', viewport: '1440x900', scenario: '观察榜按近1年收益降序：展示 8.81% 的 000465 排第一' });

  /* ── 基金详情：收益依据与数据可信度 ─────────────────────── */
  await go(p, '/fund/010803');
  await p.waitForSelector('#return-basis-card', { timeout: 10000 }).catch(() => {});
  const card010 = await p.evaluate(() => {
    const el = document.querySelector('#return-basis-card');
    return { present: !!el, text: el ? el.innerText.replace(/\s+/g, ' ').slice(0, 800) : '' };
  });
  chk('fund_010803_evidence_card_ui', card010.present && /近3年/.test(card010.text) && /\+10\.02%/.test(card010.text) &&
      /近5年/.test(card010.text) && /\+16\.04%/.test(card010.text), card010.text.slice(0, 500));
  if (card010.present) {
    await p.evaluate(() => { const el = document.querySelector('#return-basis-card'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 96); });
    await sleep(250);
  }
  await shot(p, 'fund-010803-evidence-1440.png', { route: '#/fund/010803', viewport: '1440x900', scenario: '正常分红基金 010803：3/5 年收益修正 + 收益依据卡片' });

  await go(p, '/fund/161626');
  await p.waitForSelector('#return-basis-card', { timeout: 10000 }).catch(() => {});
  const card161 = await p.evaluate(() => {
    const el = document.querySelector('#return-basis-card');
    return { present: !!el, text: el ? el.innerText.replace(/\s+/g, ' ').slice(0, 700) : '' };
  });
  chk('fund_161626_degraded_card_ui', card161.present && /降级/.test(card161.text) && /-2\.66%|-2\.65%/.test(card161.text), card161.text.slice(0, 500));
  if (card161.present) {
    await p.evaluate(() => { const el = document.querySelector('#return-basis-card'); window.scrollTo(0, el.getBoundingClientRect().top + window.scrollY - 96); });
    await sleep(250);
  }
  await shot(p, 'fund-161626-evidence-1440.png', { route: '#/fund/161626', viewport: '1440x900', scenario: '异常复权基金 161626：降级证据状态' });

  /* ── 自选：快捷筛选 + 刷新保持 + 导出 ────────────────────── */
  await go(p, '/watchlist');
  await p.waitForSelector('#watch-body tbody tr', { timeout: 8000 }).catch(() => {});
  const qbtn = p.locator('#watch-quick button', { hasText: '本期有变化' }).first();
  await qbtn.click();
  await sleep(300);
  const wl1 = await p.evaluate(() => ({
    hash: location.hash, rows: document.querySelectorAll('#watch-body tbody tr').length,
    meta: (document.querySelector('#watch-meta') || {}).innerText || '',
    codes: Array.from(document.querySelectorAll('#watch-body tbody tr td.mono')).map(x => x.innerText),
  }));
  chk('watchlist_quick_filter_works', wl1.rows === 1 && wl1.codes[0] === '472007' && /quick=changed/.test(wl1.hash), JSON.stringify(wl1));
  await p.reload({ waitUntil: 'domcontentloaded' });
  await p.waitForSelector('#watch-body tbody tr', { timeout: 8000 }).catch(() => {});
  await sleep(500);
  const wl2 = await p.evaluate(() => ({
    hash: location.hash, rows: document.querySelectorAll('#watch-body tbody tr').length,
    active: (document.querySelector('#watch-quick button.primary') || {}).innerText || '',
  }));
  chk('watchlist_quick_survives_reload', wl2.rows === 1 && /quick=changed/.test(wl2.hash) && /本期有变化/.test(wl2.active), JSON.stringify(wl2));
  await shot(p, 'watchlist-quick-1440.png', { route: '#/watchlist?quick=changed', viewport: '1440x900', scenario: '自选「本期有变化」筛选：1 行，刷新后保持' });
  await p.locator('#watch-quick button', { hasText: '全部' }).first().click();
  await sleep(300);
  const wl3 = await p.evaluate(() => ({ rows: document.querySelectorAll('#watch-body tbody tr').length, hash: location.hash }));
  chk('watchlist_quick_all_restores', wl3.rows === 5 && !/quick=/.test(wl3.hash), JSON.stringify(wl3));

  /* ── 跟踪榜：首次 / 回归 ─────────────────────────────────── */
  await go(p, '/tracker');
  await p.waitForSelector('#trk-body tbody tr', { timeout: 8000 }).catch(() => {});
  const trk = await p.evaluate(() => Array.from(document.querySelectorAll('#trk-body tbody tr')).map(tr => tr.innerText.replace(/\s+/g, ' ')).filter(t => /472007|010803/.test(t)));
  chk('tracker_returned_not_first', trk.length >= 2 && trk.every(t => /回归/.test(t)) && !trk.some(t => /首次/.test(t)), JSON.stringify(trk).slice(0, 400));
  await shot(p, 'tracker-1440.png', { route: '#/tracker', viewport: '1440x900', scenario: '跟踪榜：重新入榜显示回归而非首次' });

  /* ── 报告页：指标计数口径 ────────────────────────────────── */
  await go(p, '/report');
  await sleep(500);
  const reportText = await p.locator('body').innerText();
  chk('report_ui_metric_breakdown', /近1年实际截止同日/.test(reportText) && /近1年有值/.test(reportText) && !/本轮未刷新/.test(reportText), reportText.slice(0, 600));
  await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报：有效指标计数拆分与真实运行身份' });

  /* ── 移动端 ─────────────────────────────────────────────── */
  const mctx = await browser.newContext({ viewport: { width: 390, height: 844 }, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const m = await mctx.newPage(); m.on('pageerror', e => errs.push(e.message));
  await go(m, '/overview'); await shot(m, 'overview-mobile-390.png', { route: '#/overview', viewport: '390x844', scenario: '移动端首页摘要（入口带筛选）' });
  chk('mobile_overview_no_overflow', !(await m.evaluate(() => document.documentElement.scrollWidth > innerWidth + 1)));
  await go(m, '/rankings?change=exited');
  await m.waitForSelector('#rank-changes', { timeout: 6000 }).catch(() => {});
  await sleep(500);
  const mch = await m.evaluate(() => ({
    overflow: document.documentElement.scrollWidth - innerWidth,
    text: (document.querySelector('#rank-changes') || {}).innerText || '',
  }));
  chk('mobile_change_center_ok', mch.overflow <= 1 && /本期退出/.test(mch.text), JSON.stringify(mch).slice(0, 300));
  await shot(m, 'rankings-mobile-390.png', { route: '#/rankings?change=exited', viewport: '390x844', scenario: '移动端榜单变化筛选' });

  chk('no_page_errors', errs.length === 0, errs.join('; '));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ stage: 'Stage 6.29', captured_at: new Date().toISOString(), version: health.data && health.data.code_version, screenshots: shots }, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  console.log(JSON.stringify({ shots: shots.length, checks: checks.length, failed: checks.filter(x => !x.pass), errors: errs }, null, 2));
  await browser.close(); process.exit(checks.every(x => x.pass) ? 0 : 1);
})().catch(e => { console.error(e); process.exit(2); });

/* Stage 6.40 生产验收：单一表现榜、搜索/类型/排序、详情、对比、CSV、390 首屏 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage640/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) {
  const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {}
  return j || { error: r.status() };
}
function chk(name, pass, detail) {
  checks.push({ check: name, pass: !!pass, detail: String(typeof detail === 'object' && detail !== null ? JSON.stringify(detail) : (detail == null ? '' : detail)).slice(0, 1800) });
}
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta || {}));
}
function csvLines(text) { return text.replace(/^\ufeff/, '').trim().split(/\r?\n/); }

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
  const perf = await api(p, '/api/v1/performance/ranking');
  const d = perf.data || {};
  const rows = d.rows || [];
  facts.health = health.data; facts.publication = pub.data;
  facts.performance = Object.assign({}, d, {rows: rows.slice(0, 30), rows_total: rows.length});
  chk('health_1_8_13', health.data && health.data.code_version === '1.8.13',
      health.data && {version: health.data.code_version, tables: health.data.tables});
  chk('publication_performance_contract', pub.data && String(pub.data.screen_contract || '').startsWith('screen-bond-v13-performance'),
      pub.data && {generation: pub.data.generation, run_id: pub.data.run_id,
        screen_contract: pub.data.screen_contract, counts: pub.data.counts});
  chk('api_single_list_has_rows', d.strategy === 'performance_v1' && rows.length > 0 &&
      d.counts && d.counts.selected === rows.length, JSON.stringify({strategy: d.strategy, counts: d.counts, rows: rows.length}));
  chk('rule_metadata_present', d.rule && d.rule.calibration_asof && d.rule.mdd_caps_pct &&
      d.rule.tiered_candidates === false && d.rule.company_cap === null, JSON.stringify(d.rule));
  chk('all_rows_have_numbers', rows.every(r => r.annual_3y_pct != null && r.mdd_3y_pct != null &&
      r.category_rank != null && r.category_n != null && (r.buyable_label || '').length > 0),
      {first: rows[0]});
  chk('categories_match_group_counts', Array.isArray(d.categories) &&
      d.categories.reduce((a,c)=>a+(c.selected||0),0) === rows.length,
      d.categories);

  await p.goto(BASE + '/#/rankings', {waitUntil: 'domcontentloaded'});
  await p.waitForSelector('.perf-row', {timeout: 20000});
  await sleep(500);
  let title = await p.locator('.perf-top h1').innerText();
  let stats = await p.locator('.perf-stats').innerText();
  let pageCount = await p.locator('.perf-row').count();
  chk('page_single_performance_list', title.includes('债券基金表现榜') && stats.includes(String(rows.length)) && pageCount === Math.min(50, rows.length),
      {title, stats: stats.replace(/\n/g,' | '), pageCount});
  let oldLayers = await p.locator('#rank-layers').count();
  let oldBody = await p.locator('body').innerText();
  chk('no_candidate_layers_on_page', oldLayers === 0 && !oldBody.includes('候选分层') && !oldBody.includes('持仓待核'),
      {oldLayers, hasCandidateLayerText: oldBody.includes('候选分层')});
  await shot(p, 'performance-ranking-1440.png', {viewport: '1440x900', generation: d.generation});

  // 搜索
  const firstCode = rows[0].fcode;
  await p.fill('#perf-q', firstCode);
  await sleep(250);
  const searchRows = await p.locator('.perf-row').count();
  const searchText = await p.locator('#perf-q').inputValue();
  chk('search_filters_rows', searchText === firstCode && searchRows >= 1 &&
      (await p.locator('.perf-row').first().innerText()).includes(firstCode), {firstCode, searchRows});
  await p.fill('#perf-q', '');
  await sleep(200);

  // 类型筛选
  const cat = (d.categories || []).find(c => c.selected > 0) || d.categories[0];
  await p.selectOption('#perf-style', cat.style_code);
  await sleep(250);
  const catRows = await p.locator('.perf-row').count();
  const catText = await p.locator('.perf-row').first().innerText();
  chk('style_filter_rows_and_count', catRows > 0 && catRows <= Math.min(50, cat.selected) && catText.includes(cat.style_label),
      {cat, catRows});
  await shot(p, 'performance-filter-1440.png', {viewport: '1440x900', category: cat.style_code});
  await p.click('#perf-clear');
  await sleep(300);

  // 排序：回撤小到大
  await p.selectOption('#perf-sort', 'mdd:asc');
  await sleep(300);
  const mddAttrs = await p.locator('.perf-row').evaluateAll(els => els.slice(0, 8).map(e => Number(e.dataset.mdd)));
  const mddSorted = mddAttrs.length > 0 && mddAttrs.every((v, i) => i === 0 || !isFinite(v) || !isFinite(mddAttrs[i-1]) || mddAttrs[i-1] <= v + 1e-9);
  chk('sort_controls_work', mddSorted, {mdd: mddAttrs});
  await p.selectOption('#perf-sort', 'annual:desc');
  await sleep(300);

  // 详情弹层
  await p.locator('[data-act="detail"]').first().click();
  await p.waitForSelector('.perf-modal-box h2', {timeout: 12000});
  const modalText = await p.locator('.perf-modal-box').innerText();
  chk('detail_modal_shows_rule_evidence', modalText.includes('规则核对') && modalText.includes('三年最大回撤') &&
      modalText.includes('三年年化'), modalText.slice(0, 600));
  await shot(p, 'performance-detail-1440.png', {viewport: '1440x900', code: rows[0].fcode});
  await p.locator('.perf-close').click();
  await sleep(150);

  // 对比选择
  await p.locator('[data-act="compare"]').nth(0).click();
  await p.locator('[data-act="compare"]').nth(1).click();
  await sleep(150);
  const cmpText = await p.locator('#perf-cmp').innerText();
  chk('compare_selection', cmpText.includes('已选 2/3'), cmpText);
  await p.click('#perf-go-cmp');
  await p.waitForFunction(() => location.hash.startsWith('#/compare'), null, {timeout: 10000});
  chk('compare_navigation', (await p.evaluate(() => location.hash)).includes('codes='), await p.evaluate(() => location.hash));

  // CSV 导出
  await p.goto(BASE + '/#/rankings', {waitUntil: 'domcontentloaded'});
  await p.waitForSelector('.perf-row', {timeout: 20000});
  await sleep(400);
  const [dl] = await Promise.all([p.waitForEvent('download', {timeout: 12000}), p.click('#perf-csv')]);
  const csvAbs = path.join(OUT, 'performance-ranking.csv');
  await dl.saveAs(csvAbs);
  const lines = csvLines(fs.readFileSync(csvAbs, 'utf8'));
  chk('csv_matches_api_rows', lines.length === rows.length + 1 && lines[0].includes('fcode') &&
      lines[1].split(',')[1] === rows[0].fcode, {csvLines: lines.length, apiRows: rows.length, header: lines[0]});

  // 基金深链不出现“未找到基金”
  await p.goto(BASE + '/#/fund/' + rows[0].fcode + '?run_id=' + encodeURIComponent(d.run_id || ''), {waitUntil: 'domcontentloaded'});
  await p.waitForLoadState('networkidle').catch(() => {});
  await p.waitForFunction(code => document.body.innerText.includes(code) &&
      !document.body.innerText.includes('加载中'), rows[0].fcode, {timeout: 20000}).catch(() => {});
  await sleep(400);
  const detailBody = await p.locator('body').innerText();
  chk('fund_deeplink_loads', detailBody.includes(rows[0].fcode) && !detailBody.includes('未找到基金'),
      detailBody.slice(0, 300));
  await shot(p, 'fund-detail-1440.png', {viewport: '1440x900', code: rows[0].fcode});

  // Gen120 受控重筛日报贯通（1.8.9：单一表现榜变更行，不再列旧八榜）
  const daily = await api(p, '/api/v1/report/daily');
  const dr = (daily.data && daily.data.report) || {};
  const df = dr.facts || {};
  chk('daily_report_binds_gen120',
      String(dr.report_id || '').includes('20261222T200038-daily-19cdfc') &&
      df.formal_publication && df.formal_publication.generation === 120 &&
      df.run && df.run.daily_run_id === '20261222T200038-daily-19cdfc' &&
      df.run.screen_run_id === '20261222T200052-screen-3eedde' &&
      df.run.context_id === '6383ec7ea2a24c40bc4a9563b19b0a5d' &&
      (dr.changes || []).some(x => x.includes('债券基金表现榜 +705/-8')) &&
      !(dr.changes || []).some(x => x.includes('观察') || x.includes('新锐') || x.includes('受限')),
      {report_id: dr.report_id, changes: dr.changes, run: df.run});
  await p.goto(BASE + '/#/report', {waitUntil: 'domcontentloaded'});
  await p.waitForSelector('#daily-report-card', {timeout: 20000}).catch(() => {});
  await sleep(800);
  const reportBody = await p.locator('body').innerText();
  chk('daily_report_ui_single_board',
      reportBody.includes('20261222T200038-daily-19cdfc') &&
      reportBody.includes('债券基金表现榜 +705/-8') &&
      !reportBody.includes('观察 +0/-') && !reportBody.includes('新锐 +0/-'),
      reportBody.slice(0, 900));
  await shot(p, 'daily-report-1440.png', {viewport: '1440x900', generation: 120});

  // 旧 run_id 深链冻结版本回看（Gen118 增强榜 #2）
  await p.goto(BASE + '/#/fund/003167?run_id=20261222T073841-screen-3be3d1&tab=decision',
               {waitUntil: 'domcontentloaded'});
  await p.waitForFunction(() => document.body.innerText.includes('增强债榜'), null,
      {timeout: 20000}).catch(() => {});
  await sleep(600);
  const oldLinkBody = await p.locator('body').innerText();
  chk('old_run_link_frozen_view',
      oldLinkBody.includes('增强债榜 #2') && oldLinkBody.includes('历史快照') &&
      oldLinkBody.includes('12-22 07:38') && oldLinkBody.includes('003167'),
      oldLinkBody.slice(0, 700));
  await shot(p, 'old-link-decision-1440.png',
      {viewport: '1440x900', run_id: '20261222T073841-screen-3be3d1', code: '003167'});

  // 390 首屏
  await ctx.close();
  const mctx = await browser.newContext({viewport: {width: 390, height: 844}, locale: 'zh-CN',
    timezoneId: 'Asia/Shanghai', deviceScaleFactor: 1});
  const m = await mctx.newPage();
  const merrs = []; m.on('pageerror', e => merrs.push(e.message));
  await m.goto(BASE + '/#/rankings', {waitUntil: 'domcontentloaded'});
  await m.waitForSelector('.perf-row', {timeout: 20000});
  await sleep(600);
  const mob = await m.evaluate(() => {
    const row = document.querySelector('.perf-row');
    const r = row ? row.getBoundingClientRect() : null;
    return {scrollWidth: document.documentElement.scrollWidth, innerWidth: window.innerWidth,
      rowTop: r ? r.top : null, rowText: row ? row.innerText.slice(0, 160) : ''};
  });
  chk('mobile_390_first_candidates_visible', mob.scrollWidth <= mob.innerWidth + 1 &&
      mob.rowTop != null && mob.rowTop < 844 && mob.rowText.includes(rows[0].fcode),
      mob);
  await shot(m, 'performance-ranking-390.png', {viewport: '390x844', firstRowTop: mob.rowTop});

  // 错误页与计数
  const errsAll = errs.concat(merrs);
  facts.errs = errsAll;
  chk('no_pageerror', errsAll.length === 0, errsAll.slice(0, 5));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2), 'utf8');
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2), 'utf8');
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify(shots, null, 2), 'utf8');
  await browser.close();
  const passed = checks.filter(c => c.pass).length;
  console.log(JSON.stringify({passed, total: checks.length, failed: checks.filter(c => !c.pass),
    screenshots: shots.length, output: OUT}, null, 2));
  process.exit(passed === checks.length ? 0 : 1);
})().catch(err => { console.error(err); process.exit(2); });

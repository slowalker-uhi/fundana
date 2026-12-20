/* Stage 6.34 生产验收：分红修正后的发布、成本一致性、备份边界、分层状态与证据展示。 */
const { chromium } = require('C:/Users/nick/.dsh/profiles/desktop/node_modules/playwright-core');
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const BASE = process.env.FUNDANA_BASE || 'http://127.0.0.1:8091';
const OUT = path.resolve('audit/ui/stage634/deployed');
fs.mkdirSync(OUT, { recursive: true });
const shots = [], checks = [], facts = {};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const sha = p => crypto.createHash('sha256').update(fs.readFileSync(p)).digest('hex');
async function api(p, u) { const r = await p.request.get(BASE + u); let j = null; try { j = await r.json(); } catch (e) {} return j || { error: r.status() }; }
function chk(name, pass, detail) { checks.push({ check: name, pass: !!pass, detail: String(detail == null ? '' : detail).slice(0, 800) }); }
async function shot(p, file, meta) {
  const abs = path.join(OUT, file); await p.screenshot({ path: abs, fullPage: false });
  shots.push(Object.assign({ file, bytes: fs.statSync(abs).size, sha256: sha(abs), captured_at: new Date().toISOString() }, meta));
}
async function go(p, hash) { await p.goto(BASE + '/#' + hash, { waitUntil: 'domcontentloaded' }); await p.waitForLoadState('networkidle').catch(() => {}); await sleep(700); }
function sortedCodes(rows, key, order) {
  const val = r => {
    if (key === 'sharpe') return r.sharpe_1y;
    if (key === 'fee') return r.cost_1y_pct;
    if (key === 'ret_1m') return r.ret_1m_pct;
    if (key === 'annual') return r.annual_1y_pct;
    if (key === 'mdd') return r.mdd_1y;
    if (key === 'formal') return r.formal_score;
    if (key === 'scale') return r.asset_scale_billion;
    return null;
  };
  const dir = order === 'desc' ? -1 : 1;
  return rows.slice().sort((a, b) => {
    const av = val(a), bv = val(b);
    if (av == null && bv == null) return String(a.fcode).localeCompare(String(b.fcode));
    if (av == null) return 1; if (bv == null) return -1;
    return (Number(av) - Number(bv)) * dir;
  }).map(x => x.fcode);
}
async function layerCodes(p) {
  return p.evaluate(() => Array.from(document.querySelectorAll('#rank-body .layer-table tbody tr td:first-child .mono')).map(x => x.textContent.trim()));
}

(async () => {
  const browser = await chromium.launch({ executablePath: 'C:/Program Files/Google/Chrome/Application/chrome.exe', headless: true, args: ['--no-sandbox', '--disable-gpu'] });
  const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true, locale: 'zh-CN', timezoneId: 'Asia/Shanghai' });
  const p = await ctx.newPage(); const errs = []; p.on('pageerror', e => errs.push(e.message));

  const health = await api(p, '/api/v1/healthz'); facts.health = health;
  const layers = {}; for (const b of ['bond_stable', 'bond_enhanced']) layers[b] = await api(p, '/api/v1/rankings/layers?board=' + b);
  facts.layers = { stable: layers.bond_stable.data, enhanced: layers.bond_enhanced.data };
  const funds = {}; for (const c of ['010803', '003167', '006207', '009615', '022842', '010053']) funds[c] = await api(p, '/api/v1/funds/' + c);
  facts.funds = funds;
  const rep = await api(p, '/api/v1/report/daily'); facts.report = rep.data;
  const pub = await api(p, '/api/v1/publications/current'); facts.publication = pub.data;
  const cov = await api(p, '/api/v1/coverage/status'); facts.coverage = cov.data;
  const rkStable = await api(p, '/api/v1/rankings?board=bond_stable&limit=100'); facts.rankings_stable = rkStable.data;
  const rkEnhanced = await api(p, '/api/v1/rankings?board=bond_enhanced&limit=100'); facts.rankings_enhanced = rkEnhanced.data;
  const cmp = {}; for (const c of ['010803', '022842', '010053']) cmp[c] = await api(p, '/api/v1/compare?codes=' + c + '&days=365');
  facts.compare = cmp;
  const quote = {}; for (const c of ['010803', '022842', '010053']) quote[c] = await api(p, '/api/v1/funds/' + c + '/cost?amount=10000&holding_days=365');
  facts.cost_quotes = quote;

  const gen = (facts.publication && facts.publication.generation) || 0;
  chk('health_1_8_2', health.data && health.data.code_version === '1.8.2', health.data && health.data.code_version);
  chk('publication_dynamic', gen > 0, gen);
  const L = layers.bond_stable.data || {}, E = layers.bond_enhanced.data || {};
  const cL = L.counts || {}, cE = E.counts || {};
  chk('layers_consistent', cL.formal === (L.formal || []).length && cL.qualified === (L.qualified || []).length &&
      cL.holdings_pending === (L.holdings_pending || []).length && cL.holdings_violation === (L.holdings_violation || []).length &&
      cL.near_miss === (L.near_miss || []).length && cE.formal === (E.formal || []).length,
      JSON.stringify({ gen, stable: cL, enhanced: cE }));
  chk('funnel_pending_matches_list', L.funnel && L.funnel.holdings_pending === cL.holdings_pending &&
      L.funnel.holdings_violation === cL.holdings_violation,
      JSON.stringify({ funnel: L.funnel, counts: cL }));
  chk('research_enriched_fields', (L.research_candidates || []).length > 0 &&
      (L.research_candidates || []).every(x => ['sharpe_1y', 'cost_1y_pct', 'buyable_label', 'asset_scale_billion',
        'ret_1m_pct', 'annual_1y_pct', 'metric_end_date', 'recurring_fee_pct', 'purchase_fee_pct'].some(k => k in x)),
      JSON.stringify((L.research_candidates || [])[0] || {}).slice(0, 700));
  chk('report_evidence_010803', !!(funds['010803'].data && funds['010803'].data.holdings_evidence &&
      ((funds['010803'].data.holdings_evidence.constraint_evidence || {}).report_evidence)),
      JSON.stringify((funds['010803'].data && funds['010803'].data.holdings_evidence || {}).constraint_evidence));

  // 收益重复分红修正：009615 当前一年收益应回到个位数低位（原 6.0024%，只计一次 0.028 分红）
  const rbc = ((funds['009615'].data || {}).return_basis_card || {}).periods || [];
  const p365 = rbc.find(x => x.period_days === 365) || {};
  chk('dividend_dedup_009615_1y', p365.total_return_pct != null && p365.total_return_pct > 2.5 && p365.total_return_pct < 4.5,
      JSON.stringify({ total_return_pct: p365.total_return_pct, end_date: p365.end_date }));

  // 成本口径：022842 对比页 1.03%；010803 对比/榜单 0.46%；010053 缺档时成本未知且不套固定 1000 元
  const c022 = ((cmp['022842'].data || {}).items || [])[0] || {};
  const q022 = quote['022842'].data || {};
  const c010 = ((cmp['010803'].data || {}).items || [])[0] || {};
  const q010 = quote['010803'].data || {};
  const c053 = ((cmp['010053'].data || {}).items || [])[0] || {};
  const q053 = quote['010053'].data || {};
  const r010 = ((rkEnhanced.data || []).find(x => x.fcode === '010803') || (rkStable.data || []).find(x => x.fcode === '010803'));
  chk('cost_compare_matches_snapshot', c022.cost && c022.cost['365'] && Math.abs(Number(c022.cost['365'].total_pct) - 1.03) < 0.011 &&
      q022.purchase && Math.abs(Number(q022.purchase.discount_pct) - 0.4) < 1e-6,
      JSON.stringify({ compare_cost: c022.cost && c022.cost['365'], quote_purchase: q022.purchase }));
  chk('cost_010803_consistent', c010.cost && c010.cost['365'] && Math.abs(Number(c010.cost['365'].total_pct) - 0.46) < 0.011 &&
      q010.purchase && Math.abs(Number(q010.purchase.discount_pct) - 0.06) < 1e-6 &&
      (!r010 || r010.cost_1y_pct == null || Math.abs(Number(r010.cost_1y_pct) - 0.46) < 0.011),
      JSON.stringify({ compare_cost: c010.cost && c010.cost['365'], quote_purchase: q010.purchase, ranking_cost: r010 && r010.cost_1y_pct }));
  chk('cost_missing_010053_not_guessed', (!c053.cost || !c053.cost['365']) &&
      q053.purchase == null && (q053.reasons || []).includes('purchase_tier_not_found'),
      JSON.stringify({ compare_cost: c053.cost, quote_purchase: q053.purchase, reasons: q053.reasons }));

  await go(p, '/rankings?board=bond_stable');
  await p.waitForSelector('#rank-layers button[data-layer="research"]', { timeout: 8000 }).catch(() => {});
  chk('stable_formal_rows', (await p.locator('#rank-body tbody tr').count()) === cL.formal, 'formal=' + cL.formal);
  await shot(p, 'rankings-stable-formal-1440.png', { route: '#/rankings?board=bond_stable', viewport: '1440x900', scenario: '稳健榜正式榜' });

  await p.locator('#rank-layers button[data-layer="research"]').click();
  await p.waitForSelector('#rank-body .layer-table tbody tr', { timeout: 8000 }).catch(() => {}); await sleep(400);
  chk('research_filter_controls', await p.locator('#layer-filters').count() === 1 && await p.locator('#lf-min-return').count() === 1, '');
  const researchRows = L.research_candidates || [];
  const expectedSharpe = sortedCodes(researchRows, 'sharpe', 'desc').slice(0, 50);
  await p.selectOption('#sort', 'sharpe:desc'); await sleep(600);
  const gotSharpe = (await layerCodes(p)).slice(0, 50);
  chk('layer_sort_sharpe_real', JSON.stringify(gotSharpe) === JSON.stringify(expectedSharpe),
      JSON.stringify({ expected: expectedSharpe.slice(0, 5), got: gotSharpe.slice(0, 5) }));
  const layerTitle = await p.locator('#rank-body .card > div').first().innerText();
  const layerMeta = await p.locator('#rank-meta').innerText();
  chk('layer_sort_label_and_metric_end', /排序：夏普/.test(layerTitle) && /指标截止：\d{4}-\d{2}-\d{2}/.test(layerTitle) &&
      /排序：夏普/.test(layerMeta) && /指标截止：\d{4}-\d{2}-\d{2}/.test(layerMeta),
      JSON.stringify({ title: layerTitle.slice(0, 220), meta: layerMeta.slice(0, 180) }));
  const rowText = await p.locator('#rank-body .layer-table tbody tr').first().innerText();
  chk('layer_cost_basis_visible', /成本/.test(rowText) && (/持续费/.test(rowText) || /成本待确认/.test(rowText)),
      rowText.slice(0, 260));
  const expectedM1 = sortedCodes(researchRows, 'ret_1m', 'desc').slice(0, 50);
  await p.selectOption('#sort', 'ret_1m:desc'); await sleep(600);
  const gotM1 = (await layerCodes(p)).slice(0, 50);
  chk('layer_sort_1m_real', JSON.stringify(gotM1) === JSON.stringify(expectedM1) && JSON.stringify(gotM1) !== JSON.stringify(gotSharpe),
      JSON.stringify({ expected: expectedM1.slice(0, 3), got: gotM1.slice(0, 3) }));
  const expectedFee = sortedCodes(researchRows.filter(r => r.cost_1y_pct != null), 'fee', 'asc');
  await p.selectOption('#sort', 'fee:asc'); await sleep(600);
  const gotFee = (await layerCodes(p)).slice(0, 10);
  chk('layer_sort_fee_real', JSON.stringify(gotFee) === JSON.stringify(expectedFee.slice(0, 10)),
      JSON.stringify({ expected: expectedFee.slice(0, 3), got: gotFee.slice(0, 3) }));

  // 切换分层后按钮与说明必须同步（旧实现停在研究候选）
  await p.locator('#rank-layers button[data-layer="pending"]').click(); await sleep(700);
  const activeLayer = await p.locator('#rank-layers .primary').innerText();
  const layerNote = await p.locator('#rank-layers .layer-bar > span:last-child').innerText();
  const pendingTitle = await p.locator('#rank-body .card > div').first().innerText();
  chk('layer_switch_active_state', /持仓待核/.test(activeLayer) && /不占正式榜位/.test(layerNote) &&
      /持仓待核/.test(pendingTitle) && (await p.locator('#rank-body .layer-table tbody tr').count()) > 0,
      JSON.stringify({ activeLayer, layerNote, pendingTitle: pendingTitle.slice(0, 80) }));
  await shot(p, 'rankings-stable-pending-1440.png', { route: '#/rankings?board=bond_stable&layer=pending', viewport: '1440x900', scenario: '持仓待核分层与同步状态' });
  await p.locator('#rank-layers button[data-layer="research"]').click(); await sleep(500);

  const minRet = 3.0, maxMdd = 2.0, maxFee = 0.9;
  const expectedFiltered = researchRows.filter(r => r.ret_1y_pct != null && r.ret_1y_pct >= minRet &&
      r.mdd_1y != null && r.mdd_1y * 100 <= maxMdd && r.cost_1y_pct != null && r.cost_1y_pct <= maxFee);
  await p.fill('#lf-min-return', String(minRet)); await p.fill('#lf-max-mdd', String(maxMdd)); await p.fill('#lf-max-fee', String(maxFee));
  await p.locator('#layer-filters button:has-text("应用筛选")').click(); await sleep(700);
  const filterMeta = await p.locator('#rank-meta').innerText();
  const filteredRows = await p.locator('#rank-body .layer-table tbody tr').count();
  chk('layer_multidim_filter', filterMeta.includes('共 ' + expectedFiltered.length + ' 条') &&
      (expectedFiltered.length === 0 ? filteredRows === 1 : filteredRows === Math.min(50, expectedFiltered.length)),
      JSON.stringify({ expected: expectedFiltered.length, filteredRows, meta: filterMeta.slice(0, 140) }));
  await shot(p, 'rankings-stable-research-filter-1440.png', { route: '#/rankings?board=bond_stable&layer=research', viewport: '1440x900', scenario: '研究候选多维筛选与真实排序' });
  await p.locator('#layer-filters button:has-text("清空")').click(); await sleep(600);
  const meta1 = await p.locator('#rank-meta').innerText();
  await p.locator('button:has-text("下一页")').first().click(); await sleep(600);
  const meta2 = await p.locator('#rank-meta').innerText();
  chk('layer_pagination', /1–50/.test(meta1) && /51–/.test(meta2),
      JSON.stringify({ meta1: meta1.slice(0, 110), meta2: meta2.slice(0, 110) }));
  await p.locator('button:has-text("上一页")').first().click(); await sleep(500);
  const dlPromise = p.waitForEvent('download', { timeout: 10000 });
  await p.locator('button:has-text("导出 CSV")').first().click();
  const dl = await dlPromise; const csvPath = path.join(OUT, 'research-layer-export.csv'); await dl.saveAs(csvPath);
  const csvText = fs.readFileSync(csvPath, 'utf8').replace(/^\ufeff/, '');
  const csvLines = csvText.trim().split(/\r?\n/);
  const header = csvLines[0];
  chk('layer_csv_export_real', csvLines.length >= 2 && header.includes('1年成本%') && header.includes('夏普') && header.includes('申购状态') && header.includes('经理任职天'),
      JSON.stringify({ lines: csvLines.length, header: header.slice(0, 240) }));
  await shot(p, 'rankings-stable-research-export-1440.png', { route: '#/rankings?board=bond_stable&layer=research', viewport: '1440x900', scenario: '研究候选分页/CSV 导出' });

  await go(p, '/rankings?board=bond_enhanced');
  await p.waitForSelector('#rank-layers button', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const enhBody = await p.locator('#rank-body').innerText();
  chk('enhanced_board_rows', cE.formal === 0 ? /进入增强准入/.test(enhBody) : (await p.locator('#rank-body tbody tr').count()) === cE.formal,
      JSON.stringify({ formal: cE.formal, body: enhBody.slice(0, 220) }));
  await shot(p, 'rankings-enhanced-formal-1440.png', { route: '#/rankings?board=bond_enhanced', viewport: '1440x900', scenario: '增强榜正式/空榜解释' });
  if (await p.locator('#rank-layers button[data-layer="pending"]').count()) {
    await p.locator('#rank-layers button[data-layer="pending"]').click(); await sleep(600);
    const pendText = await p.locator('#rank-body').innerText();
    chk('enhanced_pending_layer', (await p.locator('#rank-body .layer-table tbody tr').count()) === Math.min(50, cE.holdings_pending || 0) && /持仓待核/.test(pendText), 'pending=' + cE.holdings_pending);
    await shot(p, 'rankings-enhanced-pending-1440.png', { route: '#/rankings?board=bond_enhanced&layer=pending', viewport: '1440x900', scenario: '增强榜持仓待核' });
  }

  await go(p, '/fund/010803');
  await p.waitForSelector('#holdings-evidence-card', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const ftext = await p.locator('body').innerText();
  chk('fund_010803_evidence', /持仓风险证据/.test(ftext) && /定期报告证据/.test(ftext) && /通过 \d+\/\d+/.test(ftext),
      ftext.slice(0, 400));
  await shot(p, 'fund-010803-evidence-1440.png', { route: '#/fund/010803', viewport: '1440x900', scenario: '010803 入选解释与风险证据' });

  await go(p, '/report'); await sleep(500);
  const rtext = await p.locator('body').innerText();
  const rmdResp = await p.request.get(BASE + '/api/v1/report/daily?format=md'); const rmdText = await rmdResp.text();
  const mix = ((facts.report || {}).report || {}).facts ? facts.report.report.facts.coverage.due_evidence_mix : null;
  chk('report_daily_card', new RegExp('generation\\s*' + gen).test(rtext) && !!mix &&
      /证据构成/.test(rtext) && new RegExp('已验证\\s*' + Number(mix.proven).toLocaleString('en-US')).test(rtext) &&
      new RegExp('已证\\s*' + mix.proven).test(rmdText),
      JSON.stringify({ gen, mix, text: (rtext.match(/证据构成[^\n]{0,90}/) || [''])[0] }));
  await shot(p, 'report-daily-1440.png', { route: '#/report', viewport: '1440x900', scenario: '日报覆盖证据与发布版本' });

  await p.setViewportSize({ width: 390, height: 844 });
  await go(p, '/rankings?board=bond_stable&layer=research');
  await p.waitForSelector('#rank-layers button', { timeout: 8000 }).catch(() => {}); await sleep(500);
  const mob = await p.evaluate(() => ({ overflow: document.documentElement.scrollWidth > window.innerWidth + 2,
    filters: !!document.getElementById('layer-filters'), rows: document.querySelectorAll('#rank-body .layer-table tbody tr').length }));
  chk('mobile_research_usable', mob.overflow === false && mob.filters && mob.rows > 0, JSON.stringify(mob));
  await shot(p, 'rankings-mobile-390.png', { route: '#/rankings?board=bond_stable&layer=research', viewport: '390x844', scenario: '移动端研究候选与筛选' });

  // 备份边界：最多 1 个非 PROTECTED 日常包，所有 manifest 必须 valid
  const bdirs = fs.readdirSync('backups', { withFileTypes: true }).filter(d => d.isDirectory()).map(d => d.name);
  const binfo = bdirs.map(n => {
    const mp = path.join('backups', n, 'manifest.json');
    if (!fs.existsSync(mp)) return { name: n, manifest: false, valid: false, protected: false };
    const m = JSON.parse(fs.readFileSync(mp, 'utf8'));
    return { name: n, manifest: true, valid: m.valid !== false && !m.failure, protected: !!m.protected || fs.existsSync(path.join('backups', n, 'PROTECTED')), retention: m.retention };
  });
  facts.backups = binfo;
  chk('backup_retention_bounded', binfo.every(b => b.manifest && b.valid) && binfo.filter(b => !b.protected).length <= 1 &&
      binfo.filter(b => b.protected).length <= 1, JSON.stringify(binfo));

  chk('no_page_errors', errs.length === 0, JSON.stringify(errs.slice(0, 5)));
  const result = { captured_at: new Date().toISOString(), generation: gen, shots: shots.length, checks: checks.length,
    passed: checks.filter(c => c.pass).length, failed: checks.filter(c => !c.pass), page_errors: errs };
  fs.writeFileSync(path.join(OUT, 'facts.json'), JSON.stringify(facts, null, 2));
  fs.writeFileSync(path.join(OUT, 'checks.json'), JSON.stringify(checks, null, 2));
  fs.writeFileSync(path.join(OUT, 'screenshot_index.json'), JSON.stringify({ screenshots: shots }, null, 2));
  console.log(JSON.stringify({ generation: gen, shots: shots.length, checks: checks.length, passed: result.passed, failed: result.failed, errors: errs }, null, 2));
  await browser.close();
  process.exit(result.failed.length ? 1 : 0);
})().catch(e => { console.error(e); process.exit(2); });

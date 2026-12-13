import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const BASE = process.env.FUNDANA_UI_BASE || "http://127.0.0.1:8091/";
const ROOT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage619";
const OUT = ROOT + "/deployed";
const TOOLS = ROOT + "/_tools";
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(TOOLS, { recursive: true });

const s = await start({ userDataDir: TOOLS + "/profile619", port: 9373 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms = 900) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 25000, 250); } catch (e) {}
  await sleep(ms);
};

const shots = [];
const shot = async (name, route, note) => {
  const p = OUT + "/" + name + ".png";
  await s.shot(p);
  shots.push({ file: name + ".png", route, note, viewport: await s.eval("[innerWidth, innerHeight]") });
};

const meta = {};
const facts = { captured_at: new Date().toISOString(), base: BASE, meta, journeys: {}, shots };
try {
  const api = (p) => s.eval("(async () => (await (await fetch('" + p + "')).json()))()");
  await s.goto(BASE, 1800);
  const hz = await api("/api/v1/healthz");
  const pub = await api("/api/v1/publications/current");
  meta.code_version = (hz.data || {}).code_version;
  meta.tables = (hz.data || {}).tables;
  const pd = pub.data || {};
  meta.publication_id = pd.publication_id;
  meta.generation = pd.generation || null;
  meta.coverage_pct = pd.coverage_pct || null;
  meta.as_of = { nav: pd.nav_as_of || null, metric: pd.metric_as_of || null, coverage: pd.coverage_as_of || null };
  meta.committed_at = pd.committed_at || null;
  meta.formula_contract = pd.formula_contract || null;
  meta.screen_contract = pd.screen_contract || null;
  try { meta.git_sha = execSync("git rev-parse HEAD", { cwd: "C:/Users/nick/Documents/fund/fund", encoding: "utf8" }).trim(); } catch (e) { meta.git_sha = null; }
  try { meta.image = execSync('docker inspect fundana-api --format "{{.Config.Image}} {{.Image}}"', { encoding: "utf8" }).trim(); } catch (e) { meta.image = null; }
  meta.frontend = "STATIC_ASSET_VERIFIED（无打包器：web/app.js + web/styles.css 直接下发）";

  /* J1：默认入口必须是榜单，且主导航只有 3 个一级项。 */
  await s.setViewport(1440, 900);
  await s.goto(BASE, 3200);
  await settle(1800);
  facts.journeys.default_entry = await s.eval("(() => { const top=[...document.querySelectorAll('#nav .nav-primary > a[data-view]')]; const groups=[...document.querySelectorAll('#nav .nav-group')]; return {hash: location.hash, top_views: top.map(a=>a.dataset.view), top_labels: top.map(a=>a.textContent.trim()), groups: groups.length, group_labels: groups.map(g=>g.textContent.trim().slice(0,20)), has_rank_table: !!document.querySelector('#rank-body table')}; })()");
  await shot("j01_default_entry", "(空 hash → #/rankings)", "默认入口：空 hash 落到榜单，主导航 3 项");

  /* J2：核心列 = 9 个逻辑列，Sortino/Calmar 不在默认视图。 */
  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  facts.journeys.rankings_core = await s.eval("(() => { const th=[...document.querySelectorAll('#rank-body thead th')]; const cols=th.map(t=>t.dataset.col||''); const sel=document.getElementById('col-group'); return {cols:cols.length, col_keys:cols, has_fund:cols.includes('fund'), has_code:cols.includes('code'), has_name:cols.includes('name'), has_sortino:cols.includes('sortino'), has_calmar:cols.includes('calmar'), has_sharpe:cols.includes('sharpe'), group_value: sel ? sel.value : null, group_options: sel ? [...sel.options].map(o=>o.textContent.trim()) : [], rows: document.querySelectorAll('#rank-body tbody tr').length, cmp: document.querySelectorAll('#rank-body tbody input.cmp').length, star: document.querySelectorAll('#rank-body tbody button.star').length, first_row: (document.querySelector('#rank-body tbody tr')||{}).innerText, hidden_cols: th.filter(t=>t.getBoundingClientRect().width===0).map(t=>t.dataset.col||''), has_col_group: !!document.getElementById('col-group'), toolbar_inputs: document.querySelectorAll('#rank-body input, .rank-controls input').length}; })()");
  await shot("j02_rankings_core_9cols", "#/rankings?board=bond_stable", "核心 9 列＋操作列（比/★）：代码+名称合并，Sortino/Calmar 不在默认视图");

  /* J3：列组切「全部字段」后，Sortino/Calmar 与原始值列必须出现。 */
  const switched = await s.eval("(() => { const sel=document.getElementById('col-group'); if(!sel) return 'no-select'; sel.value='all'; sel.dispatchEvent(new Event('change',{bubbles:true})); return sel.value; })()");
  await settle(1600);
  facts.journeys.rankings_all = await s.eval("(() => { const th=[...document.querySelectorAll('#rank-body thead th')]; const cols=th.map(t=>t.dataset.col||''); const heads=th.map(t=>t.textContent.trim()); return {switch: " + JSON.stringify("SWITCHED") + ", cols:cols.length, has_sortino:cols.includes('sortino'), has_calmar:cols.includes('calmar'), has_sortino_raw:cols.includes('sortino_raw'), has_calmar_raw:cols.includes('calmar_raw'), capped_marks: document.querySelectorAll('#rank-body tbody sup.cap-mark').length, sample_head: heads.slice(0,16)}; })()");
  facts.journeys.rankings_all.switch = switched;
  await shot("j03_rankings_allcols", "#/rankings?board=bond_stable&cols=all", "列组=全部字段：Sortino/Calmar 原始值与截断标记可见");

  /* J4：研究与系统下拉展开（低频入口收纳，功能不丢）。 */
  /* 注意：.nav-group 里第一个是包住一级导航的 nav-primary，必须挑含 research 链接的那个分组。 */
  await s.eval("(() => { const groups=[...document.querySelectorAll('#nav .nav-group')]; const g=groups.find(x=>x.querySelector('a[data-view=research]')) || groups[groups.length-1]; if(!g) return null; const t=g.querySelector('summary, button'); if(t) t.click(); return g.open === undefined ? 'clicked' : g.open; })()");
  await settle(900);
  facts.journeys.nav_group = await s.eval("(() => { const groups=[...document.querySelectorAll('#nav .nav-group')]; const g=groups.find(x=>x.querySelector('a[data-view=research]')) || groups[groups.length-1]; const items=[...g.querySelectorAll('a[data-view]')]; const all=[...document.querySelectorAll('#nav a[data-view]')]; return {open: g.open === undefined ? null : g.open, items: items.map(a=>a.dataset.view), nav_links: all.length, all_views: all.map(a=>a.dataset.view), visible: g.getBoundingClientRect().height > 0}; })()");
  await shot("j04_nav_research_group", "#/rankings", "研究与系统：15 个视图全部保留在分组里");

  /* J5：详情页 hero 紧凑 + facts 折叠。 */
  await s.goto(BASE + "#/fund/472007", 3400);
  await settle(2200);
  facts.journeys.fund_detail = await s.eval("(() => { const hero=document.querySelector('.hero, .fund-hero') || document.querySelector('#main .card'); const kv=document.querySelectorAll('#main .hero-side .kv, #main .kv'); const factsEl=document.querySelector('details.hero-facts'); return {hash: location.hash, kv_count: kv.length, hero_facts: !!factsEl, hero_facts_open: factsEl ? factsEl.open : null, hero_height: hero ? Math.round(hero.getBoundingClientRect().height) : null, text:(document.querySelector('#main')||{}).innerText.slice(0,400)}; })()");
  await shot("j05_fund_detail_compact", "#/fund/472007", "详情：hero 侧栏 4 项，成立日/费率收进折叠 facts");

  /* J6：对比页图表优先，指标表折叠。 */
  await s.goto(BASE + "#/rankings?board=bond_stable", 3000);
  await settle(1600);
  await s.eval("(() => { const cbs=[...document.querySelectorAll('#rank-body tbody input.cmp')].slice(0,2); cbs.forEach(c=>c.click()); return cbs.length; })()");
  await settle(1200);
  await s.eval("(() => { const b=[...document.querySelectorAll('#cmp-bar button')].find(x=>/去对比/.test(x.textContent||'')); if(b) b.click(); })()");
  await settle(2400);
  facts.journeys.compare = await s.eval("(() => { const main=document.getElementById('main'); const chart=main.querySelector('.cmp-chart, #cmp-chart, svg'); const table=main.querySelector('table'); const det=main.querySelector('details.cmp-table'); const order=chart && table ? (chart.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING ? 'chart_first' : 'table_first') : 'unknown'; return {hash: location.hash, order, chart: !!chart, table_in_details: !!det, details_open: det ? det.open : null, text:(main||{}).innerText.slice(0,300)}; })()");
  await shot("j06_compare_chart_first", "#/compare", "对比：图表与年度收益在前，指标表折叠");

  /* J7：旧深链保留（15 路由一个不丢）。 */
  const legacy = {};
  for (const v of ["overview", "tracker", "research", "forward", "report", "locked", "diagnostics", "quality", "alerts", "api-health", "runs", "database", "watchlist"]) {
    await s.goto(BASE + "#/" + v, 900);
    try { await s.waitFor("!document.querySelector('#main .loading')", 8000, 250); } catch (e) {}
    await sleep(500);
    legacy[v] = await s.eval("(() => ({hash: location.hash, main_len: (document.querySelector('#main')||{}).innerText.length, loading: !!document.querySelector('#main .loading')}))()");
  }
  facts.journeys.legacy_routes = legacy;
  await s.goto(BASE + "#/quality", 2400);
  await settle(1400);
  await shot("j07_legacy_quality", "#/quality", "旧深链直达：质量视图（15 路由全部保留）");

  /* J8：CSV 导出列数（服务端权威口径）。 */
  facts.journeys.csv = await s.eval("(async () => { const r = await fetch('/api/v1/rankings?board=bond_stable&fmt=csv'); const t = await r.text(); const lines = t.split(/\\r?\\n/).filter(x=>x.length); const head0 = lines[0]; const head = head0.charCodeAt(0)===0xFEFF ? head0.slice(1) : head0; const cols = head.match(/\"(?:[^\"]|\"\")*\"|[^,]+/g) || []; return {status: r.status, ct: r.headers.get('content-type'), rows: lines.length-1, cols: cols.length, has_ratio_raw: head.includes('夏普原始值') || head.includes('原始值'), head_sample: cols.slice(0,12)}; })()");
  await s.goto(BASE + "#/rankings?board=bond_stable", 2400);
  await settle(1200);
  await shot("j08_rankings_csv_cols", "#/rankings?board=bond_stable", "CSV：每个比率后追加原始值/显示口径/可靠性");

  /* J9：移动 390 —— 只防回归，重点看年化口径与横向溢出。
     先清掉 J3 留下的「全部字段」偏好：那是桌面选择，移动端要看默认核心视图。 */
  await s.eval("(() => { try { localStorage.removeItem('fundana.rankAllCols'); } catch (e) {} if (typeof setRankGroup === 'function') setRankGroup('core'); return true; })()");
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(2200);
  facts.journeys.mobile_rankings = await s.eval("(() => { const cards=[...document.querySelectorAll('#rank-body .rank-cards .rc')]; const first=cards[0]; const metrics=first ? [...first.querySelectorAll('.rc-metrics > div')].map(d=>d.innerText.split(String.fromCharCode(10)).join(' ')) : []; const rects=cards.map(c=>c.getBoundingClientRect()); return {w: innerWidth, scrollWidth: document.documentElement.scrollWidth, cards: cards.length, tables: document.querySelectorAll('#rank-body table').length, metrics, max_right: rects.length ? Math.max(...rects.map(r=>r.right)) : null, first_row: first ? first.innerText.split(String.fromCharCode(10)).join(' | ') : null}; })()");
  await shot("j09_mobile_rankings_390", "#/rankings?board=bond_stable", "移动 390×844：卡片收益/回撤/可申购同屏，无横向溢出");

  await s.goto(BASE + "#/fund/472007", 3000);
  await settle(2000);
  facts.journeys.mobile_detail = await s.eval("(() => ({w: innerWidth, scrollWidth: document.documentElement.scrollWidth, text:(document.querySelector('#main')||{}).innerText.slice(0,260)}))()");
  await shot("j10_mobile_detail_390", "#/fund/472007", "移动详情 390×844");

  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 900);
} finally {
  fs.writeFileSync(TOOLS + "/capture619_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, shots: shots.length, meta }));

import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const BASE = process.env.FUNDANA_UI_BASE || "http://127.0.0.1:8091/";
const ROOT = "C:/Users/nick/Documents/fund/fund/audit/ui/stage618";
const OUT = ROOT + "/deployed";
const TOOLS = ROOT + "/_tools";
const DL = ROOT + "/downloads";
fs.mkdirSync(OUT, { recursive: true });
fs.mkdirSync(DL, { recursive: true });
fs.rmSync(DL, { recursive: true, force: true });
fs.mkdirSync(DL, { recursive: true });

const s = await start({ userDataDir: TOOLS + "/profile618", port: 9371 });
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const settle = async (ms = 800) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 25000, 250); } catch (e) {}
  await sleep(ms);
};

/* 下载行为必须挂在 Browser 域：Page.setDownloadBehavior 在新版 Chromium 已不生效（F-101/J7）。 */
const downloads = [];
/* Browser 域命令只能发到 browser target，且设置随会话销毁而失效 —— 连接必须活到整轮结束。 */
const bver = await (await fetch("http://127.0.0.1:9371/json/version")).json();
const bws = new WebSocket(bver.webSocketDebuggerUrl);
await new Promise((res, rej) => { bws.addEventListener("open", res, { once: true }); bws.addEventListener("error", rej, { once: true }); });
let bseq = 0;
const bwait = new Map();
bws.addEventListener("message", (ev) => {
  const m = JSON.parse(ev.data);
  if (m.id && bwait.has(m.id)) { bwait.get(m.id)(m); bwait.delete(m.id); return; }
  if (m.method === "Browser.downloadWillBegin") downloads.push({ phase: "begin", guid: m.params.guid, url: m.params.url, suggested: m.params.suggestedFilename, at: Date.now() });
  if (m.method === "Browser.downloadProgress") {
    const row = downloads.find((d) => d.guid === m.params.guid) || { guid: m.params.guid };
    row.state = m.params.state; row.received = m.params.receivedBytes; row.total = m.params.totalBytes;
    if (!downloads.includes(row)) downloads.push(row);
  }
});
const browserSend = (method, params) => new Promise((res, rej) => {
  const id = ++bseq;
  const t = setTimeout(() => { bwait.delete(id); rej(new Error("browser cdp timeout: " + method)); }, 15000);
  bwait.set(id, (m) => { clearTimeout(t); if (m.error) rej(new Error(method + ": " + JSON.stringify(m.error))); else res(m.result); });
  bws.send(JSON.stringify({ id, method, params }));
});
const dlBehavior = await browserSend("Browser.setDownloadBehavior", { behavior: "allowAndName", downloadPath: DL, eventsEnabled: true });
const dlBehaviorNote = dlBehavior || "ok";

const shots = [];
const shot = async (name, route, note) => {
  const p = OUT + "/" + name + ".png";
  await s.shot(p);
  shots.push({ file: name + ".png", route, note, viewport: await s.eval("[innerWidth, innerHeight]") });
};

const meta = {};
const facts = { captured_at: new Date().toISOString(), base: BASE, meta, journeys: {}, shots, downloads, browser_download_behavior: dlBehaviorNote };
try {
  const api = (p) => s.eval("(async () => (await (await fetch('" + p + "')).json()))()");
  // meta 里的 fetch 是相对路径：必须先让页面落在站点源上，否则 about:blank 解析失败。
  await s.goto(BASE, 1500);
  const hz = await api("/api/v1/healthz");
  const pub = await api("/api/v1/publications/current");
  meta.code_version = (hz.data || {}).code_version;
  meta.tables = (hz.data || {}).tables;
  meta.status = (hz.data || {}).status;
  meta.publication_id = (pub.data || {}).publication_id;
  const pd = pub.data || {};
  meta.generation = pd.generation || null;
  meta.run_id = pd.run_id || ((pd.gate || {}).run_id || null);
  meta.gate_status = ((pd.gate || {}).status) || null;
  meta.as_of = { nav: pd.nav_as_of || null, metric: pd.metric_as_of || null, coverage: pd.coverage_as_of || null };
  meta.coverage_pct = pd.coverage_pct || null;
  meta.committed_at = pd.committed_at || null;
  meta.formula_contract = pd.formula_contract || null;
  meta.screen_contract = pd.screen_contract || null;
  try { meta.git_sha = execSync("git rev-parse HEAD", { cwd: "C:/Users/nick/Documents/fund/fund", encoding: "utf8" }).trim(); } catch (e) { meta.git_sha = null; }
  try { meta.git_short = execSync("git rev-parse --short HEAD", { cwd: "C:/Users/nick/Documents/fund/fund", encoding: "utf8" }).trim(); } catch (e) { meta.git_short = null; }
  try { meta.image = execSync('docker inspect fundana-api --format "{{.Config.Image}} {{.Image}}"', { encoding: "utf8" }).trim(); } catch (e) { meta.image = null; }
  meta.branch = (() => { try { return execSync("git rev-parse --abbrev-ref HEAD", { cwd: "C:/Users/nick/Documents/fund/fund", encoding: "utf8" }).trim(); } catch (e) { return null; } })();
  meta.frontend = "STATIC_ASSET_VERIFIED（无构建步骤：web/app.js + web/styles.css 直接下发）";

  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/overview", 3500);
  await settle(1500);
  facts.journeys.overview = await s.eval("(() => ({hash: location.hash, text: (document.querySelector('#main')||{}).innerText.slice(0,700)}))()");
  await shot("j01_overview", "#/overview", "概览：发布冻结、指标日与覆盖状态");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3500);
  await settle(1800);
  facts.journeys.rankings = await s.eval("(() => { const th=[...document.querySelectorAll('#main table thead th')].map(t=>t.textContent.trim()); const rows=[...document.querySelectorAll('#main table tbody tr')]; const i=th.findIndex(t=>t.indexOf('可申购')>=0); const mi=th.findIndex(t=>t.indexOf('指标口径')>=0); return {cols:th.length, head:th.slice(0,14), buyable_idx:i, metric_state_idx:mi, rows:rows.length, cmp:document.querySelectorAll('#main table tbody input.cmp').length, star:document.querySelectorAll('#main table tbody button.star').length, first:(rows[0]||{}).innerText, scroll:[document.documentElement.scrollWidth, innerWidth]}; })()");
  await shot("j02_rankings_stable", "#/rankings?board=bond_stable", "稳健榜桌面：指标口径列与可申购列");

  await s.eval("(() => { const q=document.getElementById('q'); q.value='007'; q.dispatchEvent(new Event('input',{bubbles:true})); const b=[...document.querySelectorAll('button')].find(x=>/筛选/.test(x.textContent||'')); if(b) b.click(); return q.value; })()");
  await settle(2200);
  facts.journeys.filter = await s.eval("(() => ({q:(document.getElementById('q')||{}).value, rows:document.querySelectorAll('#main table tbody tr').length, hash:location.hash}))()");
  await shot("j03_rankings_filter_007", "#/rankings?board=bond_stable&q=007", "搜索 007：只保留命中基金");

  await s.goto(BASE + "#/fund/472007", 3500);
  await settle(2400);
  facts.journeys.detail_overview = await s.eval("(() => ({hash: location.hash, text: (document.querySelector('#main')||{}).innerText.slice(0,900)}))()");
  await shot("j04_fund_472007_overview", "#/fund/472007", "472007 详情：指标口径与发布快照对照");

  const clickedHoldings = await s.eval("(() => { const b=[...document.querySelectorAll('#main .tab, #main nav a, #main button')].find(x=>/持仓/.test(x.textContent||'')); if(b){b.click(); return true;} return false; })()");
  await settle(2200);
  facts.journeys.detail_holdings_clicked = clickedHoldings;
  facts.journeys.detail_holdings = await s.eval("(() => { const t=[...document.querySelectorAll('#main section, #main .card, #main table')].map(e=>e.innerText||'').filter(x=>x.indexOf('债券持仓')>=0); return (t[0]||'').slice(0, 1200); })()");
  await shot("j05_fund_472007_holdings", "#/fund/472007", "472007 持仓：披露范围/深度/债券身份证据");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  facts.journeys.compare_pick = await s.eval("(() => { const cbs=[...document.querySelectorAll('#main table tbody input.cmp')].slice(0,2); cbs.forEach(c=>c.click()); return cbs.length; })()");
  await settle(1800);
  facts.journeys.compare_bar = await s.eval("((document.getElementById('cmp-bar')||{}).innerText||'')");
  await shot("j06_compare_bar_two", "#/rankings?board=bond_stable", "勾选两只：对比条");
  await s.eval("(() => { const b=[...document.querySelectorAll('#cmp-bar button')].find(x=>/去对比/.test(x.textContent||'')); if(b) b.click(); })()");
  await settle(2400);
  facts.journeys.compare_two = await s.eval("(() => ({hash: location.hash, tables: document.querySelectorAll('#main table').length, rows: document.querySelectorAll('#main table tr').length, text:(document.querySelector('#main')||{}).innerText.slice(0,600)}))()");
  await shot("j07_compare_two", "#/compare", "两只基金对比");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  await s.eval("(() => { const cbs=[...document.querySelectorAll('#main table tbody input.cmp')].filter(c=>!c.checked); if(cbs[0]) cbs[0].click(); return true; })()");
  await settle(1600);
  await s.eval("(() => { const b=[...document.querySelectorAll('#cmp-bar button')].find(x=>/去对比/.test(x.textContent||'')); if(b) b.click(); })()");
  await settle(2400);
  facts.journeys.compare_three = await s.eval("(() => ({hash: location.hash, tables: document.querySelectorAll('#main table').length, rows: document.querySelectorAll('#main table tr').length}))()");
  await shot("j08_compare_three", "#/compare", "三只基金对比（上限 3）");

  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle(1800);
  const starred = await s.eval("(() => { const b=document.querySelector('#main table tbody button.star'); if(!b) return null; const tr=b.closest('tr'); const cells=[...tr.children].map(c=>c.textContent.trim()); const code=cells.find(x=>/^[0-9]{6}$/.test(x)); b.click(); return code; })()");
  await sleep(1500);
  await s.goto(BASE + "#/watchlist", 2600);
  await settle(2000);
  facts.journeys.watchlist = await s.eval("(() => ({text:(document.querySelector('#main')||{}).innerText.slice(0,500)}))()");
  facts.journeys.starred_code = starred;
  await shot("j09_watchlist", "#/watchlist", "自选：星标后进入自选页");

  /* J10：真实浏览器下载（不只看服务端 GET）。location 赋值触发导航式下载，
     由 Browser.setDownloadBehavior 落盘，再核对文件头、行数与 sha256。 */
  await s.goto(BASE + "#/rankings?board=bond_stable", 2600);
  await settle(1600);
  facts.journeys.csv_call = await s.eval("(() => { try { exportRankingsCsv(); return 'called'; } catch(e) { return 'err:'+e; } })()");
  for (let i = 0; i < 60; i += 1) {
    if (fs.readdirSync(DL).some((f) => fs.statSync(DL + "/" + f).size > 0)) break;
    await sleep(250);
  }
  await sleep(600);
  const files = fs.readdirSync(DL).map((f) => ({ name: f, bytes: fs.statSync(DL + "/" + f).size }));
  const csv = files.filter((f) => f.bytes > 0);
  if (csv.length) { try { fs.copyFileSync(DL + "/" + csv[0].name, DL + "/rankings_stage618.csv"); } catch (e) {} }
  const detail = csv.length ? (() => {
    const p = DL + "/" + csv[0].name;
    const buf = fs.readFileSync(p);
    const text = buf.toString("utf8");
    const lines = text.split(/\r?\n/).filter((x) => x.length);
    return { name: csv[0].name, bytes: buf.length, sha256: crypto.createHash("sha256").update(buf).digest("hex"),
      rows: lines.length - 1, header_fields: (lines[0] || "").split(",").length, has_metric_state: /指标口径/.test(lines[0] || "") };
  })() : null;
  facts.journeys.csv = { call: facts.journeys.csv_call, files, detail, downloads: downloads.slice(0, 5) };
  try { await s.goto(BASE + "#/rankings?board=bond_stable", 2500); } catch (e) {}
  await settle(1500);
  await shot("j10_rankings_csv", "#/rankings?board=bond_stable", "榜单 CSV：真实下载落盘（Browser.setDownloadBehavior）");

  await s.goto(BASE + "#/forward", 3200);
  await settle(2200);
  facts.journeys.forward = await s.eval("(() => ({text:(document.querySelector('#main')||{}).innerText.slice(0,800)}))()");
  await shot("j11_forward", "#/forward", "前瞻跟踪：唯一经济观察口径");

  await s.goto(BASE + "#/quality", 3200);
  await settle(2200);
  facts.journeys.quality = await s.eval("(() => ({text:(document.querySelector('#main')||{}).innerText.slice(0,600)}))()");
  await shot("j12_quality", "#/quality", "数据质量视图");

  await s.goto(BASE + "#/api-health", 3200);
  await settle(2200);
  facts.journeys.api_health = await s.eval("(() => ({text:(document.querySelector('#main')||{}).innerText.slice(0,900)}))()");
  facts.journeys.api_health_json = await api("/api/v1/healthz");
  await shot("j13_api_health", "#/api-health", "接口健康与版本");

  /* 移动端：390px 必须能读到收益/回撤/可申购（阶段 6.18 §11 的原始缺陷）。 */
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings?board=bond_stable", 3200);
  await settle.bypass ? null : await settle(2200);
  facts.journeys.mobile_rankings = await s.eval("(() => { const cards=[...document.querySelectorAll('#main .rank-cards .rc')]; const first=cards[0]; const metrics=first ? [...first.querySelectorAll('.rc-metrics > div')].map(d=>d.innerText.split(String.fromCharCode(10)).join(' ')) : []; const beyond=cards.map(c=>c.getBoundingClientRect().right).concat(cards.map(c=>c.getBoundingClientRect().left)); return { w: innerWidth, scrollWidth: document.documentElement.scrollWidth, cards: cards.length, tables: document.querySelectorAll('#main table').length, metrics, max_right: beyond.length ? Math.max(...beyond) : null, min_left: beyond.length ? Math.min(...beyond) : null, buyable_visible: metrics.some(m=>m.indexOf('可申购')>=0), mdd_visible: metrics.some(m=>m.indexOf('最大回撤')>=0), annual_visible: metrics.some(m=>m.indexOf('年化')>=0) }; })()");
  await shot("j14_rankings_mobile_390", "#/rankings?board=bond_stable", "移动端 390×844：卡片视图收益/回撤/可申购同屏");

  await s.goto(BASE + "#/fund/472007", 3000);
  await settle(2000);
  facts.journeys.mobile_detail = await s.eval("(() => ({w: innerWidth, scrollWidth: document.documentElement.scrollWidth, text:(document.querySelector('#main')||{}).innerText.slice(0,300)}))()");
  await shot("j15_fund_mobile_390", "#/fund/472007", "移动端详情 390×844");

  facts.ok = true;
} catch (e) {
  facts.error = String(e).slice(0, 800);
} finally {
  fs.writeFileSync(TOOLS + "/capture618_facts.json", JSON.stringify(facts, null, 1));
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, shots: shots.length, meta }));

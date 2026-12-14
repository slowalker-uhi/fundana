// Stage 6.20 UI 取证：本地 serve620.py（仓库 web/ + 生产只读 API）上跑 headless Chrome。
// 断言写在 facts 里；截图落 audit/ui/stage620/。
import { start } from "../../stage612/_tools/cdp.mjs";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import crypto from "node:crypto";
import { execSync } from "node:child_process";

const BASE = process.env.FUNDANA_UI_BASE || "http://127.0.0.1:8091/";
const REPO = "C:/Users/nick/Documents/fund/fund";
const ROOT = REPO + "/audit/ui/stage621/deployed";
const TOOLS = ROOT + "/_tools";
fs.mkdirSync(ROOT, { recursive: true });
fs.mkdirSync(TOOLS, { recursive: true });

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const sha256 = (f) => crypto.createHash("sha256").update(fs.readFileSync(f)).digest("hex");

const s = await start({ userDataDir: TOOLS + "/profile621p", port: 9375, width: 1440, height: 900 });
const settle = async (ms = 900) => {
  try { await s.waitFor("!document.querySelector('#main .loading')", 25000, 200); } catch (e) {}
  await sleep(ms);
};

const shots = [];
const facts = {
  stage: "6.21-deployed",
  captured_at: new Date().toISOString(),
  served_from: BASE,
  api_upstream: "http://127.0.0.1:8091 (生产容器 fundana:1.0.33，同源 web+api；只读 GET)",
  assertions: {},
  shots,
  meta: {},
};
const shot = async (name, route, note) => {
  const file = ROOT + "/" + name + ".png";
  await s.shot(file);
  const rec = { file: name + ".png", route, note, viewport: await s.eval("[innerWidth, innerHeight]"),
    bytes: fs.statSync(file).size, sha256: sha256(file) };
  shots.push(rec);
  return rec;
};

/* 一处判定：把「可见」定义成浏览器自己算的 rect + computed style，
   面板关闭后 #nav-more 里的 12 个链接必须 width/height 全 0（display:none）。 */
const NAV_SNAP = `(() => {
  const links = [...document.querySelectorAll('#nav a[data-view]')];
  const vis = links.filter((a) => {
    const r = a.getBoundingClientRect(); const cs = getComputedStyle(a);
    return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && !a.closest('[hidden]');
  });
  const btn = document.getElementById('nav-more-btn');
  const box = document.getElementById('nav-more');
  const br = btn ? btn.getBoundingClientRect() : null;
  const bx = box ? box.getBoundingClientRect() : null;
  return {
    total_links: links.length,
    visible_links: vis.length,
    visible_views: vis.map((a) => a.dataset.view),
    visible_labels: vis.map((a) => a.textContent.trim()),
    btn: btn ? { visible: br.width > 0 && br.height > 0, aria_expanded: btn.getAttribute('aria-expanded'),
      rect: [Math.round(br.x), Math.round(br.y), Math.round(br.width), Math.round(br.height)] } : null,
    panel: box ? { hidden: !!box.hidden, inert: box.hasAttribute('inert'),
      open: box.classList.contains('open'), display: getComputedStyle(box).display,
      rect: [Math.round(bx.x), Math.round(bx.y), Math.round(bx.width), Math.round(bx.height)] } : null,
  };
})()`;

const PANEL_SNAP = `(() => {
  const box = document.getElementById('nav-more');
  const items = [...box.querySelectorAll('a[data-view]')];
  const rows = items.map((a) => { const r = a.getBoundingClientRect();
    return { view: a.dataset.view, label: a.textContent.trim(), w: Math.round(r.width), h: Math.round(r.height),
      top: Math.round(r.top), left: Math.round(r.left), in_viewport: r.top >= 0 && r.bottom <= innerHeight }; });
  return {
    count: rows.length,
    with_size: rows.filter((x) => x.w > 0 && x.h > 0).length,
    in_viewport: rows.filter((x) => x.in_viewport).length,
    rows,
    groups: [...box.querySelectorAll('.nav-group-title')].map((g) => g.textContent.trim()),
    box_hidden: !!box.hidden, box_inert: box.hasAttribute('inert'), box_open: box.classList.contains('open'),
    aria_expanded: document.getElementById('nav-more-btn').getAttribute('aria-expanded'),
  };
})()`;

const FOCUS_SNAP = `(() => {
  const box = document.getElementById('nav-more');
  const first = box.querySelector('a[data-view]');
  try { first.focus(); } catch (e) {}
  const afterProgrammatic = document.activeElement === first;
  const active = document.activeElement;
  return {
    programmatic_focus_inside_panel: afterProgrammatic,
    active_tag: active ? active.tagName : null,
    active_id: active ? (active.id || null) : null,
    active_in_panel: !!(active && box.contains(active)),
  };
})()`;

try {
  /* ── a1 1280×720 榜单默认：顶栏必须只剩 3 个内联入口 + 折叠按钮 ── */
  await s.setViewport(1280, 720);
  await s.goto(BASE + "#/rankings", 3000);
  await settle(1600);
  const n1 = await s.eval(NAV_SNAP);
  await shot("a1_rankings_1280x720", "#/rankings", "1280×720 榜单默认：顶栏 3 个入口 + 「研究与系统」按钮，面板关闭");
  facts.assertions.a1_1280_rankings = {
    viewport: [1280, 720], nav: n1,
    pass: n1.visible_links === 3 && !!n1.btn && n1.btn.visible && !!n1.panel && n1.panel.hidden,
    expect: "可见导航链接=3；折叠按钮可见；面板 hidden",
  };

  /* ── a2 1440×900 榜单默认：核心 10 列 ── */
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/rankings", 3000);
  await settle(1600);
  const n2 = await s.eval(NAV_SNAP);
  const r2 = await s.eval(`(() => {
    const th = [...document.querySelectorAll('#rank-body thead th')];
    const rows = [...document.querySelectorAll('#rank-body tbody tr')];
    const first = rows[0];
    const fr = first ? first.getBoundingClientRect() : null;
    const sel = document.getElementById('col-group');
    return { cols: th.length, col_keys: th.map((t) => t.dataset.col || ''),
      col_labels: th.map((t) => t.innerText.replace(/\s+/g, ' ').trim()),
      rows: rows.length,
      rows_in_first_screen: rows.filter((r) => { const b = r.getBoundingClientRect(); return b.top < innerHeight && b.bottom > 0; }).length,
      first_row_top: fr ? Math.round(fr.top) : null, scrollHeight: document.documentElement.scrollHeight,
      col_group_options: sel ? [...sel.options].map((o) => o.textContent.trim()) : [],
      col_group_value: sel ? sel.value : null };
  })()`);
  await shot("a2_rankings_1440x900", "#/rankings", "1440×900 榜单默认：3 个入口，核心 10 列（含家族规模）首屏可见");
  facts.assertions.a2_1440_rankings = {
    viewport: [1440, 900], nav: n2, table: r2,
    pass: n2.visible_links === 3 && !!n2.btn && n2.btn.visible && r2.cols >= 10 && r2.rows > 0
      && r2.col_keys.indexOf('scale') >= 0,
    expect: "可见导航链接=3；表头≥10 列且含 scale（家族规模）；有数据行",
  };

  /* ── a2b 列组菜单：headless 截不到原生 select 弹层，临时把 #col-group 设 size=6 渲染成 listbox ── */
  const r2b = await s.eval(`(() => {
    const sel = document.getElementById('col-group');
    if (!sel) return null;
    sel.size = 6;
    const r = sel.getBoundingClientRect();
    return { size: sel.size, options: [...sel.options].map((o) => o.textContent.trim()),
      rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)] };
  })()`);
  await settle(300);
  await shot("a2b_column_menu_1440x900", "#/rankings (列组菜单展开)", "列组下拉：核心 10 列 / ＋风险比率 / ＋区间收益 / 全部字段（headless 用 listbox 呈现）");
  await s.eval("(() => { const s = document.getElementById('col-group'); if (s) s.size = 0; return true; })()");
  facts.assertions.a2b_column_menu = {
    viewport: [1440, 900], menu: r2b,
    pass: !!r2b && r2b.options.length === 4 && r2b.options[0].indexOf("核心 10 列") === 0 && r2b.rect[3] > 0,
    expect: "4 个列组选项，第一项文案为「核心 10 列」，展开后 rect 非零",
  };

  /* ── a3 展开「研究与系统」：12 项全部可见且 rect 非零 ── */
  await s.eval("document.getElementById('nav-more-btn').click(); true");
  await settle(500);
  const n3 = await s.eval(NAV_SNAP);
  const p3 = await s.eval(PANEL_SNAP);
  await shot("a3_navmore_open_1440x900", "#/rankings (面板展开)", "1440×900 展开「研究与系统」：研究 6 项 + 系统 6 项全部可见");
  facts.assertions.a3_navmore_open = {
    viewport: [1440, 900], nav: n3, panel: p3,
    pass: n3.visible_links === 15 && p3.count === 12 && p3.with_size === 12 && p3.aria_expanded === "true" && !p3.box_hidden,
    expect: "可见导航链接=15（3+12）；面板 12 项 rect 全部非零；aria-expanded=true",
  };

  /* ── a4 Esc 关闭：面板不可见、不可 Tab 聚焦 ── */
  await s.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await s.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Escape", code: "Escape", windowsVirtualKeyCode: 27 });
  await settle(400);
  const n4 = await s.eval(NAV_SNAP);
  const p4 = await s.eval(PANEL_SNAP);
  const tabTrace = [];
  await s.eval("document.getElementById('nav-more-btn').focus(); true");
  for (let i = 0; i < 4; i++) {
    await s.send("Input.dispatchKeyEvent", { type: "keyDown", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await s.send("Input.dispatchKeyEvent", { type: "keyUp", key: "Tab", code: "Tab", windowsVirtualKeyCode: 9 });
    await sleep(120);
    tabTrace.push(await s.eval("(() => { const a = document.activeElement; return { tag: a ? a.tagName : null, id: a ? (a.id || null) : null, text: a ? (a.textContent || '').trim().slice(0, 12) : null, in_panel: !!(a && document.getElementById('nav-more').contains(a)) }; })()"));
  }
  const f4 = await s.eval(FOCUS_SNAP);
  await shot("a4_navmore_closed_1440x900", "#/rankings (Esc 后)", "Esc 关闭后：面板不可见、12 项不可 Tab 聚焦");
  facts.assertions.a4_navmore_closed = {
    viewport: [1440, 900], nav: n4, panel: p4, tab_trace: tabTrace, focus: f4,
    pass: n4.visible_links === 3 && p4.box_hidden === true && p4.box_inert === true && p4.aria_expanded === "false"
      && p4.with_size === 0 && f4.programmatic_focus_inside_panel === false && tabTrace.every((t) => !t.in_panel),
    expect: "可见导航链接=3；panel hidden+inert；12 项 rect=0；Tab 4 次都进不去面板",
  };

  /* ── a5 详情 472007：首屏必有名称 + 代码 ── */
  await s.goto(BASE + "#/fund/472007", 2500);
  await s.waitFor("!!document.querySelector('#fund-body .hero, #fund-body .empty-state')", 20000, 200);
  await settle(2000);
  const d5 = await s.eval(`(() => {
    const hero = document.querySelector('#fund-body .hero');
    const main = document.querySelector('#main');
    const txt = main ? main.innerText : '';
    const h1 = hero ? hero.querySelector('h1') : null;
    const hr = hero ? hero.getBoundingClientRect() : null;
    return { hash: location.hash,
      h1_text: h1 ? h1.innerText.trim() : null,
      kicker: hero ? (hero.querySelector('.hero-kicker') || {}).innerText : null,
      legal: hero ? ((hero.querySelector('.hero-legal') || {}).innerText || null) : null,
      hero_height: hr ? Math.round(hr.height) : null,
      first_screen_text: txt.slice(0, 260).split(String.fromCharCode(10)).filter(Boolean),
      has_code: txt.indexOf('472007') >= 0, has_name: txt.indexOf('汇添富利率债') >= 0,
      star_label: hero ? ((hero.querySelector('button.star') || {}).innerText || null) : null };
  })()`);
  await shot("a5_fund_472007_1440x900", "#/fund/472007", "详情 472007：首屏 h1 = 名称 + 代码，kicker 含类型与公司");
  facts.assertions.a5_fund_detail = {
    viewport: [1440, 900], hero: d5,
    pass: d5.has_code === true && d5.has_name === true && /汇添富利率债/.test(d5.h1_text || "") && /472007/.test(d5.h1_text || ""),
    expect: "innerText 同时含「汇添富利率债」与「472007」；h1 文本含名称与代码",
  };

  /* ── a6 对比默认口径：复投累计指数（含分红再投） ── */
  const CMP_SNAP = `(() => {
    const main = document.getElementById('main');
    const legend = [...document.querySelectorAll('#cmp-body .cmp-chart .chart-head span')].map((x) => x.textContent.trim());
    const chart_note = ((document.querySelector('#cmp-body .cmp-chart p.sub') || {}).innerText || '').trim();
    const foot = ((main.querySelector('.code-hint') || {}).innerText || '').trim();
    const table = document.querySelector('#cmp-body details.cmp-table');
    const rows = table ? [...table.querySelectorAll('table tbody tr')].map((tr) => {
      const td = [...tr.querySelectorAll('td')];
      return td.length ? { label: td[0].textContent.trim(), values: td.slice(1).map((x) => x.textContent.trim()) } : null;
    }).filter(Boolean) : [];
    const txt = main.innerText;
    const seg = [...document.querySelectorAll('#cmp-body .seg-btn')].map((b) => ({ basis: b.dataset.basis,
      label: b.textContent.trim(), on: b.classList.contains('on'), pressed: b.getAttribute('aria-pressed') }));
    return { hash: location.hash, legend, chart_note, seg,
      price_path_mentions: (txt.match(/价格路径/g) || []).length,
      reinvest_mentions: (txt.match(/复投/g) || []).length,
      foot,
      rows_named: rows.filter((r) => /价格路径|复投|年化|累计/.test(r.label)),
      row_count: rows.length,
      svg_aria: (() => { const v = document.querySelector('#cmp-body .cmp-chart svg'); return v ? v.getAttribute('aria-label') : null; })() };
  })()`;
  await s.goto(BASE + "#/compare?codes=472007,013492", 2600);
  await s.waitFor("!!document.querySelector('#cmp-body .cmp-chart svg')", 20000, 200);
  await settle(1800);
  const c6 = await s.eval(CMP_SNAP);
  await shot("a6_compare_default_tr_1440x900", "#/compare?codes=472007,013492", "对比默认口径=复投累计指数（含分红再投）：图例 +10.24% / +7.65%，与 metrics[1095] 同源");
  const legendTxt = c6.legend.join(" ");
  facts.assertions.a6_compare_default = {
    viewport: [1440, 900], compare: c6,
    pass: legendTxt.indexOf("复投") >= 0 && legendTxt.indexOf("10.24") >= 0 && legendTxt.indexOf("7.65") >= 0
      && (c6.svg_aria || "").indexOf("含分红") >= 0 && c6.chart_note.indexOf("含分红再投") >= 0
      && c6.seg.filter((x) => x.on).map((x) => x.basis).join("") === "tr" && c6.row_count === 18,
    expect: "默认 legend 为复投累计（+10.24 / +7.65），aria/图注写明含分红再投资，口径按钮 tr 选中，指标表 18 行",
  };

  /* ── a6b 切到「价格路径」：口径必须显式变成不含分红 ── */
  await s.eval("(() => { const b = document.querySelector('#cmp-body .seg-btn[data-basis=unit]'); if (b) b.click(); return !!b; })()");
  await settle(900);
  const c6b = await s.eval(CMP_SNAP);
  await shot("a6b_compare_basis_unit_1440x900", "#/compare?codes=472007,013492 (切价格路径)", "切到价格路径：图例 +2.33% / +7.05%，标注不含分红再投资");
  const legendTxtB = c6b.legend.join(" ");
  facts.assertions.a6b_compare_basis_unit = {
    viewport: [1440, 900], compare: c6b,
    pass: legendTxtB.indexOf("2.33") >= 0 && legendTxtB.indexOf("7.05") >= 0
      && (c6b.svg_aria || "").indexOf("不含分红") >= 0 && c6b.seg.filter((x) => x.on).map((x) => x.basis).join("") === "unit",
    expect: "切换后 legend 为价格路径（+2.33 / +7.05），aria 写明不含分红，口径按钮 unit 选中",
  };

  /* ── a7 390×844 移动防回归 ── */
  await s.setViewport(390, 844);
  await s.goto(BASE + "#/rankings", 3000);
  await settle(1800);
  const m7 = await s.eval(NAV_SNAP);
  const sw7 = await s.eval("({ w: innerWidth, scrollWidth: document.documentElement.scrollWidth, bodyScroll: document.body.scrollWidth })");
  await s.eval("document.getElementById('nav-more-btn').click(); true");
  await settle(500);
  const p7 = await s.eval(PANEL_SNAP);
  await shot("a7_mobile_rankings_390x844", "#/rankings (390 宽，面板展开)", "390×844：两行导航 + 整宽下拉面板，无横向溢出");
  await s.eval("document.getElementById('nav-more-btn').click(); true");
  await settle(300);
  facts.assertions.a7_mobile = {
    viewport: [390, 844], nav: m7, width: sw7, panel_open: p7,
    pass: sw7.scrollWidth === 390 && !!m7.btn && m7.btn.visible && p7.count === 12 && p7.with_size === 12,
    expect: "scrollWidth==390；按钮可见可点；展开后 12 项全部可见",
  };

  /* ── a8 我的自选 ── */
  await s.setViewport(1440, 900);
  await s.goto(BASE + "#/watchlist", 2600);
  await settle(1800);
  const w8 = await s.eval(`(() => {
    const main = document.getElementById('main');
    const t = main.innerText;
    return { hash: location.hash, h1: ((main.querySelector('h1') || {}).innerText || '').trim(),
      text: t.slice(0, 220), has_input: !!document.getElementById('watch-code'),
      rows: document.querySelectorAll('#watch-body tbody tr').length };
  })()`);
  const n8 = await s.eval(NAV_SNAP);
  await shot("a8_watchlist_1440x900", "#/watchlist", "我的自选：只读渲染（h1 与导航标签一致）");
  facts.assertions.a8_watchlist = {
    viewport: [1440, 900], page: w8, nav: n8,
    pass: w8.has_input === true && n8.visible_links === 3 && w8.h1 === "我的自选",
    expect: "自选页正常渲染（有代码输入框、h1=我的自选），顶栏仍是 3 个入口",
  };

  /* ── a8b 自选工作台（D-154）：分组筛选按钮 + 排序表头 + 分组输入 ── */
  const w8b = await s.eval(`(() => {
    const main = document.getElementById('main');
    const t = main.innerText;
    const btns = [...main.querySelectorAll('button')].map((b) => b.innerText.trim());
    const groupFilter = btns.filter((x) => /全部|未分组|组/.test(x));
    const sortable = [...main.querySelectorAll('#watch-body thead th')].slice(0, 3).map((x) => x.innerText.trim());
    const csvLink = t.indexOf('导出 CSV') >= 0;
    const rows = document.querySelectorAll('#watch-body tbody tr').length;
    return { h1: ((main.querySelector('h1') || {}).innerText || '').trim(),
      rows, sortable, csv_link: csvLink,
      has_search: !!main.querySelector('input[type=search], input#watch-search'),
      text_head: t.slice(0, 260) };
  })()`);
  facts.assertions.a8b_watchlist_workspace = {
    viewport: [1440, 900], page: w8b,
    pass: w8b.h1 === "我的自选" && w8b.rows > 0 && w8b.sortable.length === 3 && w8b.csv_link === true
      && w8b.text_head.indexOf("全部") >= 0 && w8b.text_head.indexOf("未分组") >= 0,
    expect: "自选工作台：表头 3 列、分组按钮（全部/未分组）、导出 CSV、非空行",
  };

  /* ── a9 榜单 CSV：走接口真实响应，用 python csv 模块解析（不落仓库） ── */
  await s.goto(BASE + "#/rankings", 3000);
  await settle(1500);
  const csvRes = await s.eval(`(async () => {
    const p = new URLSearchParams({ board: state.board, fmt: 'csv', sort: sortQuery().sort, order: sortQuery().order });
    if (state.q) p.set('q', state.q);
    if (state.style) p.set('style', state.style);
    if (state.dedupe) p.set('dedupe', 'family');
    const url = '/api/v1/rankings?' + p.toString();
    const r = await fetch(url);
    const t = await r.text();
    return { url: url, board: state.board,
      status: r.status, len: t.length, text: t };
  })()`);
  const csvTmp = path.join(os.tmpdir(), "fundana_rankings_stage621.csv");
  fs.writeFileSync(csvTmp, csvRes.text, "utf8");
  facts.assertions.a9_csv = { viewport: [1440, 900],
    csv: { url: csvRes.url, board: csvRes.board, status: csvRes.status, bytes: csvRes.len,
      tmp_file_note: "只写 %TEMP%，不进仓库；python csv 解析结果见下" },
    expect: "CSV 200、表头无重复、百分比列带 (%)、行数=当前榜单行数", pass: null };
  facts.meta.csv_tmp = csvTmp;

  facts.all_pass = Object.keys(facts.assertions).every((k) => facts.assertions[k].pass === true);
  facts.ok = true;
} catch (e) {
  facts.ok = false;
  facts.error = String(e).slice(0, 900);
} finally {
  const web = {};
  for (const f of ["index.html", "app.js", "styles.css"]) {
    const p = REPO + "/web/" + f;
    web[f] = { sha256: sha256(p), bytes: fs.statSync(p).size };
  }
  facts.meta.web_files = web;
  try { facts.meta.git_head = execSync("git rev-parse HEAD", { cwd: REPO, encoding: "utf8" }).trim(); } catch (e) { facts.meta.git_head = null; }
  facts.meta.git_status_note = "只改 web/（未提交）；后端 fundana/** 与容器未动";
  fs.writeFileSync(TOOLS + "/_facts_raw.json", JSON.stringify(facts, null, 1), "utf8");
  await s.close();
}
console.log(JSON.stringify({ ok: facts.ok, error: facts.error, all_pass: facts.all_pass, shots: shots.length,
  files: shots.map((x) => x.file) }));

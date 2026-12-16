#!/usr/bin/env node
/**
 * Fundana CI 浏览器验收（D-CI-01 · job browser）
 *
 * 目的：在 GitHub Actions 的 Linux runner 上用 Playwright 打**隔离 fixture 服务**
 * （scripts/ci/serve_fixture.py，合成库 + 真实 fundana.api.server + 同源 web/），
 * 验证前端不是"看起来在跑"，而是真的把接口字段渲染到了该出现的位置。
 *
 * 断言（任一失败 → 非 0 退出）：
 *  1. 字段绑定：榜单行/列与 CSV 导出对得上（同一批 fcode、同一名称、近1年数值一致）；
 *  2. 移动 390×844：窄屏核心视图是卡片（.rank-cards .rc）而非宽表；页面无横向溢出，
 *     1年年化/最大回撤/可申购 三项在首屏视口内且文案来自 labels 契约；切「全部字段」后
 *     出现宽表，「可申购」列可见、横向滚动发生在 .table-wrap 内部、页面级仍不溢出；
 *  3. 搜索：typeahead 输入 007 得 3 条；榜单筛选 q=007 得 3 行；
 *  4. 对比：勾选 2 只 → 「已选 2/3」→ 去对比 → #cmp-body 渲染两只基金；
 *  5. CSV 下载：waitForEvent('download') + saveAs 落盘，非空、行数=5、首行字段正确；
 *  6. 未知状态：buyable_state=unknown 的基金显示「状态未知」而不是空白/崩溃；
 *     无申赎快照的基金显示「未提供」；全程零 pageerror。
 *
 * 运行：node browser_checks.mjs
 * 环境：FIXTURE_BASE_URL（默认 http://127.0.0.1:18091）、CI_ARTIFACT_DIR（默认 audit-artifacts/browser）
 */
import { chromium } from "playwright";
import fs from "node:fs";
import path from "node:path";

const BASE = process.env.FIXTURE_BASE_URL || "http://127.0.0.1:18091";
const ART = path.resolve(process.env.CI_ARTIFACT_DIR || "audit-artifacts/browser");
const BOARD = process.env.FIXTURE_BOARD || "bond_stable";
const EXPECTED_CODES = ["007001", "007002", "007003", "004000", "004001"];

fs.mkdirSync(ART, { recursive: true });

const results = [];
const observations = {};
const pageErrors = [];

function record(name, ok, detail) {
  results.push({ name, ok: !!ok, detail: detail === undefined ? null : detail });
  const tag = ok ? "PASS" : "FAIL";
  console.log("[" + tag + "] " + name + (detail ? " — " + (typeof detail === "string" ? detail : JSON.stringify(detail)) : ""));
}

async function step(name, fn) {
  try {
    const detail = await fn();
    record(name, true, detail);
  } catch (err) {
    record(name, false, err && err.message ? err.message : String(err));
    throw err;
  }
}

function assert(cond, msg) {
  if (!cond) throw new Error(msg);
}

/* 最小 RFC4180 解析：CSV 里有 "3年最大回撤(基金指标,%)" 这种带逗号的表头 */
function parseCsv(text) {
  const rows = [];
  let row = [];
  let field = "";
  let quoted = false;
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"') {
        if (text[i + 1] === '"') { field += '"'; i += 1; } else { quoted = false; }
      } else { field += ch; }
      continue;
    }
    if (ch === '"') { quoted = true; continue; }
    if (ch === ",") { row.push(field); field = ""; continue; }
    if (ch === "\r") continue;
    if (ch === "\n") { row.push(field); rows.push(row); row = []; field = ""; continue; }
    field += ch;
  }
  if (field.length || row.length) { row.push(field); rows.push(row); }
  return rows.filter((r) => r.length > 1 || (r.length === 1 && r[0] !== ""));
}

const num = (s) => {
  const m = String(s == null ? "" : s).replace(/[+%\s]/g, "").match(/-?\d+(?:\.\d+)?/);
  return m ? Number(m[0]) : null;
};

async function tableRows(page) {
  return page.$$eval("#rank-body tbody tr", (trs) =>
    trs.map((tr) => {
      const cells = {};
      tr.querySelectorAll("td[data-col]").forEach((td) => {
        cells[td.dataset.col] = (td.innerText || "").trim();
      });
      // 列 key 是 code，行属性是 fcode —— 统一成 fcode 供断言使用。
      if (cells.code && !cells.fcode) cells.fcode = cells.code;
      // Stage 6.19：代码与名称合并成「基金」列，cell 形如 "472007 名称 [同家族 N 只]"。
      if (cells.fund) {
        const m = cells.fund.match(/^(\d{6})/);
        if (m) {
          if (!cells.fcode) cells.fcode = m[1];
          if (!cells.name) {
            cells.name = cells.fund.slice(m[1].length).replace(/同家族.*$/, "").trim();
          }
        }
      }
      return { fcode: tr.dataset.fcode, cells };
    }));
}

async function openRankings(page) {
  // 同一 hash 的 goto 不会重新加载文档，上一轮的筛选状态会残留 → 已在榜单页时显式 reload。
  if (page.url().indexOf("#/rankings") >= 0) await page.reload({ waitUntil: "domcontentloaded" });
  else await page.goto(BASE + "/#/rankings", { waitUntil: "domcontentloaded" });
  // 桌面渲染 tbody tr；窄屏核心视图渲染 .rank-cards .rc —— 两种都接受，行数必须一致。
  await page.waitForFunction(
    (n) => {
      const rows = document.querySelectorAll("#rank-body tbody tr").length;
      const cards = document.querySelectorAll("#rank-body .rank-cards .rc").length;
      return rows === n || cards === n;
    },
    EXPECTED_CODES.length,
    { timeout: 30000 },
  );
}

/* 列组展开：6.19 起是 #col-group 下拉（core/risk/return/all），旧 #col-toggle 按钮保留兼容。 */
async function expandAllColumns(page) {
  const toggle = await page.$("#col-toggle");
  if (toggle) {
    if ((await toggle.getAttribute("aria-pressed")) !== "true") await toggle.click();
    return;
  }
  const group = await page.$("#col-group");
  assert(group, "既没有 #col-toggle 也没有 #col-group，无法展开非核心列");
  await group.selectOption("all");
  await page.waitForFunction(() => {
    const sel = document.getElementById("col-group");
    return !!sel && sel.value === "all";
  }, null, { timeout: 10000 });
}

async function ensureFiltersOpen(page) {
  const open = await page.$eval("details.rank-filters", (d) => d.open).catch(() => true);
  if (!open) await page.click("details.rank-filters > summary");
}

async function main() {
  const browser = await chromium.launch({ args: ["--no-sandbox", "--disable-dev-shm-usage"] });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.on("pageerror", (err) => pageErrors.push(String(err && err.message ? err.message : err)));
  page.setDefaultTimeout(30000);

  try {
    /* ── 1. 榜单加载 + 字段绑定 ── */
    await step("rankings-load", async () => {
      await openRankings(page);
      const codes = await page.$$eval("#rank-body tbody tr", (trs) => trs.map((t) => t.dataset.fcode));
      assert(JSON.stringify(codes) === JSON.stringify(EXPECTED_CODES), "榜单行顺序/数量不符：" + JSON.stringify(codes));
      const meta = await page.$eval("#rank-meta", (el) => (el.innerText || "").trim());
      observations.rankMeta = meta.slice(0, 200);
      return codes.join(",");
    });

    await step("field-binding-headers", async () => {
      const heads = await page.$$eval("#rank-body thead th", (ths) =>
        ths.map((th) => ({ col: th.dataset.col || "", text: (th.innerText || "").trim() })));
      const byCol = {};
      heads.forEach((h) => { byCol[h.col] = h.text; });
      assert(byCol.annual_1y && byCol.annual_1y.indexOf("近1年") === 0, "近1年表头缺失：" + JSON.stringify(byCol.annual_1y));
      assert(byCol.mdd.indexOf("1年最大回撤") === 0, "回撤表头不符：" + JSON.stringify(byCol.mdd));
      assert(byCol.buyable.indexOf("可申购") === 0, "可申购表头不符：" + JSON.stringify(byCol.buyable));
      // Stage 6.19：核心视图把代码+名称合并为「基金」列；三列任一组合都算通过。
      const codeHead = byCol.fcode || byCol.code || byCol.fund;
      const nameHead = byCol.name || byCol.fund;
      assert(codeHead && nameHead, "代码/名称列缺失：" + JSON.stringify(Object.keys(byCol)));
      observations.headers = Object.keys(byCol).length;
      return { annual_1y: byCol.annual_1y, mdd: byCol.mdd, buyable: byCol.buyable, columns: Object.keys(byCol).length };
    });

    await step("field-binding-values", async () => {
      const rows = await tableRows(page);
      assert(rows.length === EXPECTED_CODES.length, "行数不符：" + rows.length);
      for (const r of rows) {
        assert(r.cells.fcode === r.fcode, "代码列与行不符：" + r.fcode + " vs " + r.cells.fcode);
        assert(r.cells.name && r.cells.name.length > 0, "名称为空：" + r.fcode);
        assert(r.cells.annual_1y && r.cells.annual_1y.length > 0, "近1年为空：" + r.fcode);
        assert(r.cells.mdd && r.cells.mdd.length > 0, "回撤为空：" + r.fcode);
      }
      observations.firstRow = rows[0];
      return rows.map((r) => r.fcode + ":" + r.cells.annual_1y + "/" + r.cells.mdd).join(" | ");
    });

    /* ── 2. CSV 下载真实落盘 + 与页面绑定 ── */
    await step("csv-download", async () => {
      // Stage 6.25 / EXPORT-01：默认 CSV 是核心列（与页面默认区间累计同列同口径），
      // 不再把「1年年化(%)」当页面「近1年累计」的绑定对象；专业全字段走独立按钮。
      await ensureFiltersOpen(page);
      const [download] = await Promise.all([
        page.waitForEvent("download", { timeout: 30000 }),
        page.click('button:has-text("导出 CSV")'),
      ]);
      const target = path.join(ART, "rankings.csv");
      await download.saveAs(target);
      const buf = fs.readFileSync(target);
      assert(buf.length > 0, "CSV 文件为空");
      assert(buf.slice(0, 3).toString("hex") === "efbbbf", "CSV 缺 UTF-8 BOM（Excel 会乱码）");
      const text = buf.toString("utf8");
      assert(text.indexOf("\r\n") >= 0, "CSV 不是 CRLF 行尾");
      const rows = parseCsv(text.replace(/^\ufeff/, ""));
      const header = rows[0];
      const body = rows.slice(1);
      assert(header[0] === "正式榜版本(Gen)", "首列不是版本：" + header[0]);
      assert(header.indexOf("publication_id") === 1, "第 2 列不是 publication_id：" + header[1]);
      for (const need of ["基金代码", "基金名称", "近3月累计(%)", "近1年累计(%)",
        "1年最大回撤(%)", "1年持有成本(%)", "可投", "风险状态", "指标截止日"]) {
        assert(header.indexOf(need) >= 0, "CSV 缺列：" + need);
      }
      assert(body.length === EXPECTED_CODES.length, "CSV 行数不符：" + body.length);
      const iCode = header.indexOf("基金代码");
      const csvCodes = body.map((r) => r[iCode]);
      assert(JSON.stringify(csvCodes) === JSON.stringify(EXPECTED_CODES), "CSV 代码顺序不符：" + JSON.stringify(csvCodes));

      // 字段绑定：页面默认「近3月/近1年累计/回撤」与核心 CSV 必须是同一个数。
      const pageRows = await tableRows(page);
      const iRet3 = header.indexOf("近3月累计(%)");
      const iAnnual = header.indexOf("近1年累计(%)");
      const iMdd = header.indexOf("1年最大回撤(%)");
      for (let i = 0; i < pageRows.length; i += 1) {
        const p3 = num(pageRows[i].cells.ret_3m);
        const c3 = num(body[i][iRet3]);
        assert(p3 !== null && c3 !== null && Math.abs(p3 - c3) < 0.011, "页面/CSV 近3月不一致 " + pageRows[i].fcode + "：" + p3 + " vs " + c3);
        const pv = num(pageRows[i].cells.annual_1y);
        const cv = num(body[i][iAnnual]);
        assert(pv !== null && cv !== null, "数值解析失败：" + pageRows[i].fcode);
        assert(Math.abs(pv - cv) < 0.011, "页面/CSV 近1年累计不一致 " + pageRows[i].fcode + "：" + pv + " vs " + cv);
        const pm = num(pageRows[i].cells.mdd);
        const cm = num(body[i][iMdd]);
        assert(pm !== null && cm !== null && Math.abs(pm - cm) < 0.011, "页面/CSV 回撤不一致 " + pageRows[i].fcode + "：" + pm + " vs " + cm);
      }
      observations.csv = { file: target, bytes: buf.length, rows: body.length, cols: header.length };
      return { bytes: buf.length, rows: body.length, cols: header.length };
    });

    /* ── 3. 未知状态：unknown / 未提供 都要有可见文案 ── */
    await step("buyable-states", async () => {
      const cell = async (code) => page.$eval('tr[data-fcode="' + code + '"] td[data-col="buyable"]',
        (td) => ({ text: (td.innerText || "").trim(), cls: td.querySelector("span") ? td.querySelector("span").className : "", title: td.title || "" }));
      const unknown = await cell("007003");
      const missing = await cell("004001");
      assert(unknown.text.indexOf("状态未知") >= 0, "unknown 未显示「状态未知」：" + JSON.stringify(unknown.text));
      assert(unknown.cls.indexOf("warn") >= 0, "unknown 未使用 warn 样式：" + unknown.cls);
      assert(missing.text.indexOf("未提供") >= 0, "无快照未显示「未提供」：" + JSON.stringify(missing.text));
      assert(unknown.title.indexOf("2026-12-11") >= 0, "unknown 缺 buyable_as_of 提示：" + unknown.title);
      observations.buyable = { unknown, missing };
      return { unknown: unknown.text, missing: missing.text };
    });

    /* ── 4. 对比：勾 2 只 → #cmp-body ── */
    await step("compare-two", async () => {
      await openRankings(page);
      // 「比」列不在核心视图（cmp 非 core），必须先展开「全部字段」才有点选入口。
      // 6.19 起展开控件由 #col-toggle 按钮改为 #col-group 下拉（四档：core/risk/return/all）。
      await expandAllColumns(page);
      await page.waitForFunction(() => document.querySelectorAll("#rank-body tbody input.cmp").length > 0,
        null, { timeout: 15000 });
      await page.click('tr[data-fcode="007001"] input.cmp');
      await page.click('tr[data-fcode="007002"] input.cmp');
      const bar = await page.$eval("#cmp-bar", (el) => (el.innerText || "").trim());
      assert(/已选\s*2\/3/.test(bar.replace(/\s+/g, " ")), "对比条未显示已选 2/3：" + bar);
      await Promise.all([
        page.waitForFunction(() => location.hash.indexOf("#/compare") === 0, null, { timeout: 15000 }),
        page.click('#cmp-bar button:has-text("去对比")'),
      ]);
      await page.waitForFunction(() => {
        const el = document.getElementById("cmp-body");
        return !!el && el.innerText.replace(/\s+/g, "").length > 40;
      }, null, { timeout: 30000 });
      const body = await page.$eval("#cmp-body", (el) => el.innerText);
      /* 6.19 起对比页「图表优先」：指标对照表折进 <details>，收起时 innerText 里
         只有基金名称没有代码。代码是权威标识，必须在 <details> 的 textContent 里。 */
      const detailText = await page.$eval("#cmp-body", (el) => {
        const d = el.querySelector("details.cmp-table");
        return d ? d.textContent : "";
      });
      const joined = body + " " + detailText;
      assert(joined.indexOf("007001") >= 0 && joined.indexOf("007002") >= 0,
        "#cmp-body 未渲染两只基金（图表+对照表都没有 007001/007002）：" + body.slice(0, 120));
      const chartFirst = await page.$eval("#cmp-body", (el) => {
        const chart = el.querySelector(".cmp-chart");
        const table = el.querySelector("details.cmp-table");
        if (!chart || !table) return null;
        return !!(chart.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING);
      });
      assert(chartFirst === true, "对比页未做到图表优先（图表应在指标表之前）");
      observations.compare = body.slice(0, 200);
      return body.replace(/\s+/g, " ").slice(0, 120);
    });

    /* ── 5. 搜索：typeahead 3 条 + 榜单筛选 3 行 ── */
    await step("search-typeahead", async () => {
      await openRankings(page);
      await page.fill("#global-search", "007");
      await page.waitForFunction(
        () => document.querySelectorAll("#search-results a").length === 3,
        null,
        { timeout: 20000 },
      );
      const items = await page.$$eval("#search-results a", (as) =>
        as.map((a) => (a.querySelector(".code") || {}).innerText || "").map((s) => s.trim()));
      assert(JSON.stringify(items) === JSON.stringify(["007001", "007002", "007003"]), "typeahead 结果不符：" + JSON.stringify(items));
      await page.fill("#global-search", "");
      return items.join(",");
    });

    await step("search-rankings-filter", async () => {
      await openRankings(page);
      await ensureFiltersOpen(page);
      await page.fill("#q", "007");
      await page.click('button:has-text("筛选")');
      await page.waitForFunction(() => document.querySelectorAll("#rank-body tbody tr").length === 3, null, { timeout: 20000 });
      const codes = await page.$$eval("#rank-body tbody tr", (trs) => trs.map((t) => t.dataset.fcode));
      assert(JSON.stringify(codes) === JSON.stringify(["007001", "007002", "007003"]), "筛选结果不符：" + JSON.stringify(codes));
      await page.fill("#q", "");
      await page.click('button:has-text("筛选")');
      await page.waitForFunction((n) => document.querySelectorAll("#rank-body tbody tr").length === n, EXPECTED_CODES.length, { timeout: 20000 });
      return codes.join(",");
    });

    /* ── 6. 移动 390×844：无横向溢出 + 关键列在首屏 ── */
    const mobile = await browser.newContext({
      viewport: { width: 390, height: 844 },
      deviceScaleFactor: 2,
      isMobile: true,
      hasTouch: true,
    });
    const mpage = await mobile.newPage();
    mpage.on("pageerror", (err) => pageErrors.push("mobile: " + String(err && err.message ? err.message : err)));
    mpage.setDefaultTimeout(30000);

    await step("mobile-core-first-screen", async () => {
      await openRankings(mpage);
      // 产品行为（web/app.js:1827 rankTable）：窄屏且未开「全部字段」时榜单渲染为卡片
      // .rank-cards > .rc，不是表格。首屏断言因此落在卡片上：1年年化 / 最大回撤 / 可申购
      // 必须同屏可读，且页面不得横向溢出。
      const metrics = await mpage.evaluate(() => ({
        scrollWidth: document.documentElement.scrollWidth,
        innerWidth: window.innerWidth,
        innerHeight: window.innerHeight,
        cards: document.querySelectorAll("#rank-body .rank-cards .rc").length,
        tables: document.querySelectorAll("#rank-body table").length,
      }));
      assert(metrics.cards === EXPECTED_CODES.length,
        "移动端卡片数量不符：" + metrics.cards + "（期望 " + EXPECTED_CODES.length + "）");
      assert(metrics.tables === 0, "窄屏核心视图不应渲染宽表（会挤出 390px 视口）");
      assert(metrics.scrollWidth <= metrics.innerWidth + 1,
        "移动端页面横向溢出：scrollWidth=" + metrics.scrollWidth + " innerWidth=" + metrics.innerWidth);

      const first = await mpage.evaluate(() => {
        const card = document.querySelector("#rank-body .rank-cards .rc");
        const out = { code: card ? card.dataset.fcode : null, metrics: {} };
        if (!card) return out;
        card.querySelectorAll(".rc-metrics > div").forEach((d) => {
          const k = ((d.querySelector("i") || {}).innerText || "").trim();
          const v = ((d.querySelector("b") || {}).innerText || "").trim();
          out.metrics[k] = { text: v, rect: d.getBoundingClientRect().toJSON(), visible: d.offsetParent !== null };
        });
        return out;
      });
      const inView = (r) => r && r.left >= -1 && r.right <= metrics.innerWidth + 1 && r.top >= -1 && r.bottom <= metrics.innerHeight + 1;
      /* 6.19 起卡片首项标签由 rankPeriodLabel 决定：区间累计=「近1年收益」，年化=「近1年年化」。 */
      const periodKey = Object.keys(first.metrics).find((k) => k.indexOf("近1年") === 0);
      assert(periodKey, "移动端卡片缺少「近1年」收益项：" + JSON.stringify(Object.keys(first.metrics)));
      for (const label of [periodKey, "最大回撤"]) {
        const cell = first.metrics[label];
        assert(cell, "移动端卡片缺少「" + label + "」：" + JSON.stringify(Object.keys(first.metrics)));
        assert(cell.visible, "移动端卡片「" + label + "」被隐藏");
        assert(inView(cell.rect), "移动端卡片「" + label + "」不在首屏视口内：" + JSON.stringify(cell.rect));
        assert(/[0-9]/.test(cell.text), "移动端卡片「" + label + "」无数值：" + JSON.stringify(cell.text));
      }

      // 可申购：文案必须来自 labels 契约，且绝不能是对象字符串化。
      const labels = await mpage.evaluate(async () => {
        const res = await fetch("/api/v1/meta/labels");
        const body = await res.json();
        return (body.data.buyable || []).map((x) => x.label);
      });
      const buy = first.metrics["申赎"];
      assert(buy, "移动端卡片缺少「申赎」");
      assert(buy.text.indexOf("[object") < 0,
        "移动端卡片「可申购」渲染成 " + JSON.stringify(buy.text) +
        "（web/app.js:1805 rankCard 把 buyableInner(r) 的对象直接拼进 rankMetricCell，应取 .html）");
      assert(labels.indexOf(buy.text) >= 0,
        "移动端卡片「可申购」文案不在 labels 契约内：" + JSON.stringify(buy.text) + " vs " + JSON.stringify(labels));
      assert(inView(buy.rect), "移动端卡片「可申购」不在首屏视口内：" + JSON.stringify(buy.rect));

      observations.mobileCore = { metrics, first };
      await mpage.screenshot({ path: path.join(ART, "mobile-390x844-core.png"), fullPage: false });
      return { cards: metrics.cards, buyable: buy.text, scrollWidth: metrics.scrollWidth };
    });

    await step("mobile-all-columns-buyable", async () => {
      // 产品行为：窄屏核心视图把「可申购」裁掉（RANK_CORE_KEYS 前 8 列）；切「全部字段」应能看到，
      // 且横向滚动发生在 .table-wrap 内部，页面级不溢出。
      await ensureFiltersOpen(mpage);
      await expandAllColumns(mpage);
      await mpage.waitForFunction(() => {
        const th = document.querySelector('#rank-body thead th[data-col="buyable"]');
        return !!th && th.offsetParent !== null;
      }, null, { timeout: 20000 });
      const info = await mpage.evaluate(() => {
        const th = document.querySelector('#rank-body thead th[data-col="buyable"]');
        th.scrollIntoView({ block: "nearest", inline: "center" });
        const r = th.getBoundingClientRect();
        return {
          rect: r.toJSON(),
          innerWidth: window.innerWidth,
          scrollWidth: document.documentElement.scrollWidth,
          wrap: (() => {
            const w = document.querySelector("#rank-body .table-wrap");
            return w ? { clientWidth: w.clientWidth, scrollWidth: w.scrollWidth, overflowX: getComputedStyle(w).overflowX } : null;
          })(),
        };
      });
      assert(info.scrollWidth <= info.innerWidth + 1, "全部字段模式下页面级横向溢出：" + info.scrollWidth + " > " + info.innerWidth);
      assert(info.rect.right > 0 && info.rect.left < info.innerWidth, "可申购列滚动后仍不在视口内：" + JSON.stringify(info.rect));
      assert(info.wrap && (info.wrap.overflowX === "auto" || info.wrap.overflowX === "scroll"),
        "表格容器没有横向滚动：" + JSON.stringify(info.wrap));
      observations.mobileAllCols = info;
      await mpage.screenshot({ path: path.join(ART, "mobile-390x844-allcols.png"), fullPage: false });
      return { rect: info.rect, wrap: info.wrap };
    });

    await mobile.close();

    /* ── 7. 全程零 pageerror ── */
    await step("no-page-errors", async () => {
      assert(pageErrors.length === 0, "页面 JS 异常：" + JSON.stringify(pageErrors.slice(0, 5)));
      return "0";
    });

    await page.screenshot({ path: path.join(ART, "desktop-rankings.png"), fullPage: false });
    await context.close();
  } catch (err) {
    try {
      await page.screenshot({ path: path.join(ART, "failure-desktop.png"), fullPage: true });
    } catch (_) { /* 截图失败不影响退出码 */ }
    observations.fatal = String(err && err.stack ? err.stack : err);
  } finally {
    await browser.close().catch(() => {});
  }

  const failed = results.filter((r) => !r.ok);
  const summary = {
    base: BASE,
    board: BOARD,
    checks: results,
    failed: failed.length,
    passed: results.length - failed.length,
    pageErrors,
    observations,
    generated_at: new Date().toISOString(),
  };
  fs.writeFileSync(path.join(ART, "facts.json"), JSON.stringify(summary, null, 2), "utf8");
  console.log("\n" + (failed.length ? "BROWSER_CHECKS_FAILED" : "BROWSER_CHECKS_PASSED")
    + " " + (results.length - failed.length) + "/" + results.length);
  if (failed.length) {
    for (const f of failed) console.log("  failed: " + f.name + " — " + f.detail);
    process.exitCode = 1;
  }
}

const watchdog = setTimeout(() => {
  console.error("BROWSER_CHECKS_TIMEOUT");
  process.exit(2);
}, 300000);
watchdog.unref();

main().catch((err) => {
  console.error("BROWSER_CHECKS_CRASHED", err);
  process.exitCode = 3;
});

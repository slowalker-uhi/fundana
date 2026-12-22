/* Fund-ANA Stage 6.40 — 单一表现名单视图（独立于旧候选分层 UI） */
(function () {
  "use strict";
  const API = "/api/v1";
  const S = { data: null, q: "", style: "", sort: "annual", order: "desc", page: 1, size: 50, compare: [] };

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function fmt(v, n) {
    if (v == null || isNaN(Number(v))) return "—";
    return Number(v).toFixed(n == null ? 2 : n);
  }
  function pct(v, n) {
    if (v == null || isNaN(Number(v))) return "—";
    var x = Number(v);
    return (x > 0 ? "+" : "") + x.toFixed(n == null ? 2 : n) + "%";
  }
  function cls(v) { return v == null ? "" : (Number(v) > 0 ? "up" : (Number(v) < 0 ? "down" : "")); }
  async function api(path, opts) {
    var headers = Object.assign({"Accept": "application/json"}, (opts && opts.headers) || {});
    var tk = localStorage.getItem("fundana_api_token") || "";
    if (tk) headers["Authorization"] = "Bearer " + tk;
    var r = await fetch(API + path, Object.assign({}, opts || {}, {headers: headers}));
    var j = await r.json().catch(function () { return null; });
    if (!r.ok || !j || !j.ok) {
      var msg = (j && j.error && (j.error.message || j.error.code)) || ("HTTP " + r.status);
      throw new Error(msg);
    }
    return j;
  }
  function parseHashQuery() {
    var raw = (location.hash || "").split("?")[1] || "";
    var p = new URLSearchParams(raw);
    S.q = p.get("q") || "";
    S.style = p.get("style") || "";
    S.sort = p.get("sort") || S.sort;
    S.order = p.get("order") || S.order;
    var pg = parseInt(p.get("page") || "1", 10);
    S.page = pg > 0 ? pg : 1;
  }
  function syncHash() {
    var p = new URLSearchParams();
    if (S.q) p.set("q", S.q);
    if (S.style) p.set("style", S.style);
    if (S.sort !== "annual") p.set("sort", S.sort);
    if (S.order !== "desc") p.set("order", S.order);
    if (S.page > 1) p.set("page", String(S.page));
    var qs = p.toString();
    try { history.replaceState(null, "", "#/rankings" + (qs ? "?" + qs : "")); } catch (e) {}
  }
  function rowsFiltered() {
    if (!S.data) return [];
    var q = S.q.trim().toLowerCase();
    var out = (S.data.rows || []).filter(function (r) {
      if (S.style && r.style_code !== S.style) return false;
      if (!q) return true;
      return String(r.fcode).toLowerCase().indexOf(q) >= 0 ||
        String(r.name || "").toLowerCase().indexOf(q) >= 0;
    });
    var dir = S.order === "asc" ? 1 : -1;
    out.sort(function (a, b) {
      if (S.sort === "mdd") return ((a.mdd_3y_pct == null ? 1e9 : a.mdd_3y_pct) -
        (b.mdd_3y_pct == null ? 1e9 : b.mdd_3y_pct)) * dir;
      if (S.sort === "one_year") return ((a.annual_1y_pct == null ? -1e9 : a.annual_1y_pct) -
        (b.annual_1y_pct == null ? -1e9 : b.annual_1y_pct)) * dir;
      return ((a.annual_3y_pct == null ? -1e9 : a.annual_3y_pct) -
        (b.annual_3y_pct == null ? -1e9 : b.annual_3y_pct)) * dir ||
        ((a.mdd_3y_pct == null ? 1e9 : a.mdd_3y_pct) -
          (b.mdd_3y_pct == null ? 1e9 : b.mdd_3y_pct));
    });
    return out;
  }
  function optionList(cats, selected) {
    return (cats || []).map(function (c) {
      return '<option value="' + esc(c.style_code) + '"' + (selected === c.style_code ? " selected" : "") +
        '>' + esc(c.style_label) + '（入选 ' + (c.selected || 0) + '）</option>';
    }).join("");
  }
  function catTable(cats) {
    return (cats || []).map(function (c) {
      return '<div class="perf-cat">' +
        '<div class="perf-cat-head"><b>' + esc(c.style_label) + '</b><span>' + (c.selected || 0) +
        ' / ' + (c.n || 0) + ' 只</span></div>' +
        '<div class="perf-cat-meta">同类中位 ' + pct(c.median_annual_3y_pct) +
        ' · 回撤上限 ≤' + fmt(c.mdd_cap_pct) + '%</div></div>';
    }).join("");
  }
  function rowHtml(r, i) {
    var checked = S.compare.indexOf(r.fcode) >= 0;
    return '<article class="perf-row" data-code="' + esc(r.fcode) +
        '" data-mdd="' + esc(r.mdd_3y_pct == null ? "" : r.mdd_3y_pct) +
        '" data-annual="' + esc(r.annual_3y_pct == null ? "" : r.annual_3y_pct) + '">' +
      '<div class="perf-c-rank"><span class="lbl">同类</span><b>' + esc(r.category_rank || "—") +
        '</b><small>/' + esc(r.category_n || "—") + '</small></div>' +
      '<div class="perf-c-name"><a href="' + esc("#/fund/" + r.fcode + "?run_id=" + (S.data.run_id || "")) +
        '" class="perf-fund-link"><b>' + esc(r.name || r.fcode) + '</b></a>' +
        '<div class="mono small muted">' + esc(r.fcode) + '</div></div>' +
      '<div class="perf-c-style"><span class="badge">' + esc(r.style_label) + '</span>' +
        '<div class="tiny muted">中位 ' + pct(r.category_median_annual_3y_pct) + '</div></div>' +
      '<div class="perf-c-val"><span class="lbl">近三年年化</span><b class="' + cls(r.annual_3y_pct) + '">' +
        pct(r.annual_3y_pct) + '</b></div>' +
      '<div class="perf-c-val"><span class="lbl">三年最大回撤</span><b class="' + cls(-Math.abs(r.mdd_3y_pct || 0)) + '">' +
        (r.mdd_3y_pct == null ? "—" : fmt(r.mdd_3y_pct) + "%") + '</b></div>' +
      '<div class="perf-c-val"><span class="lbl">近一年</span><b class="' + cls(r.annual_1y_pct) + '">' +
        pct(r.annual_1y_pct) + '</b></div>' +
      '<div class="perf-c-buy"><span class="lbl">申赎状态</span><span class="badge ' +
        (r.buyable_state === "confirmed_no" ? "warn" : "") + '">' + esc(r.buyable_label) + '</span></div>' +
      '<div class="perf-c-actions">' +
        '<button type="button" class="btn-sm" data-act="detail" data-code="' + esc(r.fcode) + '">详情</button>' +
        '<button type="button" class="btn-sm' + (checked ? " selected" : "") + '" data-act="compare" data-code="' +
        esc(r.fcode) + '">' + (checked ? "已选对比" : "对比") + '</button>' +
        '<button type="button" class="btn-sm" data-act="watch" data-code="' + esc(r.fcode) + '">自选</button>' +
      '</div></article>';
  }
  function renderMain($main) {
    if (!S.data) return;
    var d = S.data, c = d.counts || {};
    var narrow = window.innerWidth <= 760;
    var toolbarHtml =
        '<div class="perf-toolbar">' +
          '<label class="perf-search"><span>搜索</span><input id="perf-q" type="search" value="' + esc(S.q) +
            '" placeholder="基金代码或名称" aria-label="搜索基金代码或名称"></label>' +
          '<label><span>类型</span><select id="perf-style" aria-label="按类型筛选"><option value="">全部类型</option>' +
            optionList(d.categories, S.style) + '</select></label>' +
          '<label><span>排序</span><select id="perf-sort" aria-label="排序">' +
            '<option value="annual:desc"' + (S.sort === "annual" && S.order === "desc" ? " selected" : "") + '>三年年化 高→低</option>' +
            '<option value="mdd:asc"' + (S.sort === "mdd" && S.order === "asc" ? " selected" : "") + '>三年最大回撤 小→大</option>' +
            '<option value="one_year:desc"' + (S.sort === "one_year" && S.order === "desc" ? " selected" : "") + '>近一年 高→低</option>' +
          '</select></label>' +
          '<button id="perf-csv" type="button" class="btn-sm">导出当前名单 CSV</button>' +
          '<button id="perf-clear" type="button" class="btn-sm">清空条件</button>' +
          '<span id="perf-cmp" class="perf-cmp"></span>' +
        '</div>';
    if (narrow) toolbarHtml = '<details class="perf-toolbar-wrap"><summary>搜索、类型筛选与导出</summary>' +
      toolbarHtml + '</details>';
    $main.innerHTML =
      '<div class="perf-page">' +
        '<div class="perf-top">' +
          '<div><div class="perf-kicker">Fund-ANA · 单一正式名单</div>' +
          '<h1>债券基金表现榜</h1>' +
          '<p class="sub">近三年同一个截止日，只看复权收益与回撤。入选就是入选，未入选不会出现在这里。</p></div>' +
          '<div class="perf-version"><b>第 ' + esc(d.generation) + ' 版</b><span>净值/指标截至 ' +
            esc(d.nav_as_of || "—") + '</span><span>发布 ' + esc((d.published_at || "").slice(0, 16).replace("T", " ")) +
            '</span></div>' +
        '</div>' +
        '<div class="perf-stats">' +
          '<div><b>' + fmt(c.universe, 0) + '</b><span>债券基金份额</span></div>' +
          '<div><b>' + fmt(c.eligible_representatives, 0) + '</b><span>可比较基金</span></div>' +
          '<div><b>' + fmt(c.selected, 0) + '</b><span>本次入选</span></div>' +
          '<div><b>' + fmt(c.categories, 0) + '</b><span>同类分组</span></div>' +
        '</div>' +
        '<details class="perf-rule"><summary>入选规则与依据（点开）</summary>' +
          '<p><b>入选：</b>同一截止日三年复权年化为正，达到同类中位数，并且三年最大回撤不超过本类上限。' +
          '每只基金只保留一个按固定规则选出的代表份额；不按规模、费率、经理、持仓披露、公司名额或候选分层淘汰。</p>' +
          '<p class="small muted">三年回撤上限在 2025-12-31 季度快照上按各类型第 75 百分位预先冻结，' +
          '不按本次入选人数反推。同一只基金的 A/C 等份额只展示代表份额。历史表现不代表未来收益。</p>' +
          '<p class="small muted">当前版本 <span class="mono">' + esc(d.screen_contract) + '</span> · 数据口径：单位净值 + 已核验分红/拆分事件复权总收益；' +
          '分类来自可核验 API 字段与基金合同基准。证据等级：历史表现观察（非收益预测）。</p>' +
        '</details>' +
        '<div class="perf-cats">' + catTable(d.categories) + '</div>' +
        toolbarHtml +
        '<div id="perf-result" aria-live="polite"></div>' +
        '<div id="perf-modal" class="perf-modal" hidden></div>' +
      '</div>';
    bind($main);
    paintList($main);
  }
  function paintList($main) {
    var list = rowsFiltered(), total = list.length;
    var pages = Math.max(1, Math.ceil(total / S.size));
    if (S.page > pages) S.page = pages;
    var start = (S.page - 1) * S.size, part = list.slice(start, start + S.size);
    var box = $main.querySelector("#perf-result");
    if (!box) return;
    box.innerHTML =
      '<div class="perf-list-head"><div><b>' + fmt(total, 0) + '</b> 只入选基金' +
        (S.q || S.style ? '（筛选后）' : '') + ' · 第 ' + (start + 1) + '–' + (start + part.length) +
        ' 条 · 数据截至 ' + esc(S.data.nav_as_of || "—") + '</div>' +
        '<div class="small muted">同类名次只在所属类型内比较，不设跨类型总名次</div></div>' +
      (part.length ? part.map(rowHtml).join("") :
        '<div class="card perf-empty">没有符合条件的入选基金' + ((S.q || S.style) ? '。可清空搜索或类型筛选。' : '。') + '</div>') +
      '<div class="perf-pager">' +
        '<button type="button" class="btn-sm" id="perf-prev"' + (S.page <= 1 ? " disabled" : "") + '>上一页</button>' +
        '<span>第 ' + S.page + ' / ' + pages + ' 页</span>' +
        '<button type="button" class="btn-sm" id="perf-next"' + (S.page >= pages ? " disabled" : "") + '>下一页</button>' +
      '</div>';
    paintCmp($main);
    var prev = box.querySelector("#perf-prev"), next = box.querySelector("#perf-next");
    if (prev) prev.onclick = function () { S.page--; syncHash(); paintList($main); window.scrollTo(0, 0); };
    if (next) next.onclick = function () { S.page++; syncHash(); paintList($main); window.scrollTo(0, 0); };
  }
  function paintCmp($main) {
    var el = $main.querySelector("#perf-cmp");
    if (!el) return;
    el.innerHTML = S.compare.length
      ? '已选 ' + S.compare.length + '/3 <button type="button" class="btn-sm primary" id="perf-go-cmp">去对比</button>'
      : '可勾选最多 3 只进行基金对比';
    var go = el.querySelector("#perf-go-cmp");
    if (go) go.onclick = function () {
      location.hash = "#/compare?codes=" + encodeURIComponent(S.compare.join(","));
    };
  }
  function bind($main) {
    var q = $main.querySelector("#perf-q");
    if (q) q.oninput = function () { S.q = q.value; S.page = 1; syncHash(); paintList($main); };
    var st = $main.querySelector("#perf-style");
    if (st) st.onchange = function () { S.style = st.value; S.page = 1; syncHash(); paintList($main); };
    var so = $main.querySelector("#perf-sort");
    if (so) so.onchange = function () {
      var p = so.value.split(":"); S.sort = p[0]; S.order = p[1]; S.page = 1; syncHash(); paintList($main);
    };
    var csv = $main.querySelector("#perf-csv");
    if (csv) csv.onclick = function () {
      var u = API + "/performance/ranking?fmt=csv";
      if (S.q) u += "&q=" + encodeURIComponent(S.q);
      if (S.style) u += "&style=" + encodeURIComponent(S.style);
      var tk = localStorage.getItem("fundana_api_token") || "";
      fetch(u, {headers: tk ? {"Authorization": "Bearer " + tk} : {}}).then(function (r) { return r.blob(); }).then(function (b) {
        var a = document.createElement("a"), url = URL.createObjectURL(b);
        a.href = url; a.download = "债券基金表现榜_" + (S.data.nav_as_of || "latest") + ".csv";
        document.body.appendChild(a); a.click(); a.remove(); setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
      }).catch(function (e) { alert("导出失败：" + e.message); });
    };
    var clear = $main.querySelector("#perf-clear");
    if (clear) clear.onclick = function () {
      S.q = ""; S.style = ""; S.sort = "annual"; S.order = "desc"; S.page = 1; syncHash(); renderMain($main);
    };
    $main.onclick = function (ev) {
      var b = ev.target.closest ? ev.target.closest("[data-act]") : null;
      if (!b) return;
      var code = b.getAttribute("data-code"), act = b.getAttribute("data-act");
      if (act === "compare") {
        var i = S.compare.indexOf(code);
        if (i >= 0) S.compare.splice(i, 1);
        else if (S.compare.length >= 3) { alert("最多选择 3 只基金对比"); return; }
        else S.compare.push(code);
        paintList($main);
      } else if (act === "detail") {
        openDetail($main, code);
      } else if (act === "watch") {
        api("/watchlist", {method: "POST", headers: {"Content-Type": "application/json"},
          body: JSON.stringify({fcode: code, source: "performance_ranking"})})
          .then(function () { b.textContent = "已加自选"; b.disabled = true; })
          .catch(function (e) { alert("加入自选：" + e.message); });
      }
    };
  }
  function openDetail($main, code) {
    var m = $main.querySelector("#perf-modal");
    if (!m) return;
    m.hidden = false;
    m.innerHTML = '<div class="perf-modal-box"><p class="loading">加载详情…</p></div>';
    api("/performance/fund?code=" + encodeURIComponent(code) + "&run_id=" + encodeURIComponent(S.data.run_id || ""))
      .then(function (res) {
        var d = res.data, sc = d.scores || {}, checks = d.checks || {};
        function checkRow(k, v) {
          if (!v || typeof v !== "object") return "";
          var pass = v.pass ? "通过" : "未通过";
          var limit = v.min != null ? "≥ " + fmt(v.min) + "%" : (v.max != null ? "≤ " + fmt(v.max) + "%" : "—");
          return '<tr><td>' + esc(({"annual_3y":"三年年化","annual_3y_positive":"三年年化为正","mdd_3y":"三年最大回撤"})[k] || k) +
            '</td><td class="num">' + (v.value == null ? "—" : fmt(v.value) + "%") +
            '</td><td class="num">' + esc(limit) + '</td><td>' + (v.pass ? "<span class='good'>通过</span>" : "<span class='warn'>未通过</span>") + '</td></tr>';
        }
        var reasons = (d.reasons || []).map(function (r) { return '<li>' + esc(r.label || r.code) + '</li>'; }).join("");
        m.innerHTML = '<div class="perf-modal-box" role="dialog" aria-modal="true" aria-label="基金详情">' +
          '<button type="button" class="perf-close" aria-label="关闭">×</button>' +
          '<div class="perf-detail-head"><div><div class="small muted">' + esc(d.style_label || "") + '</div>' +
          '<h2>' + esc(d.name || d.fcode) + '</h2><div class="mono small">' + esc(d.fcode) + '</div></div>' +
          '<div class="perf-detail-status"><span class="badge ' + (d.selected ? "good" : "warn") + '">' +
            (d.selected ? "本次入选" : "本次未入选") + '</span><span class="badge">' + esc(d.buyable_label || "状态未知") + '</span></div></div>' +
          '<div class="perf-detail-grid">' +
            '<div><span>三年年化</span><b>' + pct(sc.annual_3y_pct) + '</b></div>' +
            '<div><span>三年最大回撤</span><b>' + (sc.mdd_3y_pct == null ? "—" : fmt(sc.mdd_3y_pct) + "%") + '</b></div>' +
            '<div><span>近一年</span><b>' + pct(sc.annual_1y_pct) + '</b></div>' +
            '<div><span>同类名次</span><b>' + esc(sc.category_rank == null ? "—" : sc.category_rank + " / " + sc.category_n) + '</b></div>' +
            '<div><span>同类中位</span><b>' + pct(sc.category_median_annual_3y_pct) + '</b></div>' +
            '<div><span>回撤上限</span><b>' + fmt(sc.category_mdd_cap_pct) + '%</b></div>' +
          '</div>' +
          '<h3>规则核对</h3>' +
          (Object.keys(checks).length ? '<div class="table-wrap"><table><thead><tr><th>条件</th><th class="num">实际</th><th class="num">标准</th><th>结论</th></tr></thead><tbody>' +
            Object.keys(checks).map(function (k) { return checkRow(k, checks[k]); }).join("") + '</tbody></table></div>' :
            '<p class="small muted">该基金未进入数值比较。</p>') +
          (reasons ? '<h3>未入选原因 / 备注</h3><ul class="perf-reasons">' + reasons + '</ul>' : '') +
          '<p class="small muted">数据截至 ' + esc(d.nav_as_of) + ' · 指标截止 ' + esc(d.metric_as_of) +
          ' · 发布第 ' + esc(d.generation) + ' 版。三年回撤上限冻结于 ' + esc(sc.mdd_calibration_asof || "2025-12-31") +
          '。历史表现不预测未来。</p>' +
          '<div class="perf-detail-actions"><a class="btn-sm" href="' + esc(d.link || "#/fund/" + d.fcode) + '">打开完整基金页</a>' +
            '<button type="button" class="btn-sm perf-modal-cmp">' + (S.compare.indexOf(d.fcode) >= 0 ? "已选对比" : "加入对比") + '</button></div>' +
          '</div>';
        var close = m.querySelector(".perf-close");
        if (close) close.onclick = function () { m.hidden = true; m.innerHTML = ""; };
        var cmp = m.querySelector(".perf-modal-cmp");
        if (cmp) cmp.onclick = function () {
          var i = S.compare.indexOf(d.fcode);
          if (i >= 0) S.compare.splice(i, 1);
          else if (S.compare.length >= 3) { alert("最多选择 3 只基金对比"); return; }
          else S.compare.push(d.fcode);
          cmp.textContent = S.compare.indexOf(d.fcode) >= 0 ? "已选对比" : "加入对比"; paintCmp($main);
        };
        m.onclick = function (ev) { if (ev.target === m) { m.hidden = true; m.innerHTML = ""; } };
      })
      .catch(function (e) {
        m.innerHTML = '<div class="perf-modal-box"><button type="button" class="perf-close">×</button><p class="err">加载失败：' + esc(e.message) + '</p></div>';
        var c = m.querySelector(".perf-close"); if (c) c.onclick = function () { m.hidden = true; };
      });
  }

  async function render(state, $main) {
    if (!document.getElementById("performance-css")) {
      var lk = document.createElement("link");
      lk.id = "performance-css"; lk.rel = "stylesheet"; lk.href = "/performance.css";
      document.head.appendChild(lk);
    }
    parseHashQuery();
    S.q = S.q || (state && state.q) || "";
    S.data = null;
    $main.innerHTML = '<p class="loading">正在加载表现榜…</p>';
    try {
      var res = await api("/performance/ranking");
      S.data = res.data;
      renderMain($main);
    } catch (e) {
      $main.innerHTML = '<div class="card perf-empty"><h1>债券基金表现榜</h1><p class="err">' +
        esc(e.message) + '</p><p class="small muted">当前发布尚未切换到新的表现规则；旧榜单仍保留在历史版本中。</p>' +
        '<p><a href="#/overview">查看系统概览</a></p></div>';
    }
  }
  window.PerformanceRanking = {render: render};
})();

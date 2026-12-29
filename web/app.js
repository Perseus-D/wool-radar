(function () {
  "use strict";

  const DATA = window.__WOOL_RADAR_DATA__ || { meta: {}, diff: {}, perks: [], live_leads: { candidates: [] } };
  const STORAGE_KEY = "wool_radar_v2_state";

  const defaultState = {
    theme: "light",
    view: "today", // today | added_today | expiring_today | all | live | diff | reminders | expired
    category: "all",
    region: "all",
    sort: "recommended",
    query: "",
    liveSource: "all",
    stack: ["google_ai_pro", "cn_bank_pay", "github"],
    onlyMatched: false,
    claimedIds: [],
    reminders: {},
    customPerks: [],
  };

  let state;
  try {
    state = { ...defaultState, ...JSON.parse(localStorage.getItem(STORAGE_KEY) || "{}") };
  } catch {
    state = { ...defaultState };
  }
  if (state.view === "expired_today") state.view = "expiring_today";

  const save = () => {
    try { localStorage.setItem(STORAGE_KEY, JSON.stringify(state)); } catch {}
  };

  const PERK_LIST_VIEWS = ["today", "added_today", "expiring_today", "all", "expired"];
  const allPerks = () => [...state.customPerks, ...(DATA.perks || [])];
  const liveCandidates = () => (DATA.live_leads && DATA.live_leads.candidates) || [];

  function todayAddedIdSet() {
    const ids = new Set(((DATA.diff && DATA.diff.added) || []).map((x) => x.id));
    state.customPerks.forEach((p) => {
      if (p.status !== "expired") ids.add(p.id);
    });
    return ids;
  }

  function getTodayAddedPerks() {
    const ids = todayAddedIdSet();
    return allPerks().filter((p) => ids.has(p.id) && p.status !== "expired");
  }

  function isExpiringToday(p) {
    if (!p || p.status === "expired" || !p.expires_at) return false;
    const d = daysUntil(p.expires_at);
    return d !== null && d <= 0;
  }

  function getExpiringTodayPerks() {
    return allPerks().filter(isExpiringToday);
  }

  function esc(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");
  }

  function showToast(msg) {
    const el = document.getElementById("toast");
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove("show"), 2300);
  }

  function daysUntil(dateStr) {
    if (!dateStr) return null;
    const now = new Date();
    const today = new Date(now.getFullYear(), now.getMonth(), now.getDate());
    const [y, m, d] = dateStr.split("-").map(Number);
    return Math.round((new Date(y, m - 1, d) - today) / 86400000);
  }

  function addDaysIso(days) {
    const dt = new Date();
    dt.setDate(dt.getDate() + days);
    return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
  }

  function isMatched(perk) {
    if (!state.stack.length) return false;
    return (perk.stack_triggers || []).some((t) => state.stack.includes(t));
  }

  function applyTheme() {
    document.documentElement.setAttribute("data-theme", state.theme);
    const btn = document.getElementById("btn-theme-toggle");
    if (btn) {
      const dark = state.theme === "dark";
      btn.innerHTML = dark
        ? `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" width="14" height="14" aria-hidden="true"><circle cx="8" cy="8" r="3"/><path d="M8 1.6v1.4M8 13v1.4M1.6 8H3M13 8h1.4M3.5 3.5l1 1M11.5 11.5l1 1M12.5 3.5l-1 1M4.5 11.5l-1 1"/></svg><span>浅色</span>`
        : `<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" width="14" height="14" aria-hidden="true"><path d="M13 9.7A5.4 5.4 0 0 1 6.3 3a5.5 5.5 0 1 0 6.7 6.7Z"/></svg><span>深色</span>`;
    }
  }

  function statusBadge(status) {
    const map = {
      expiring_soon: ["badge-urgent", "即将截止"],
      new: ["badge-new", "今日新增"],
      active: ["badge-active", "有效"],
      expired: ["badge-expired", "已失效"],
    };
    const [cls, txt] = map[status] || ["badge-muted", status];
    return `<span class="badge ${cls}">${esc(txt)}</span>`;
  }

  function diffLabel(d) {
    return { easy: "极简", medium: "中等", hard: "高门槛" }[d] || d;
  }

  function buildIcs(perk, cancelDate) {
    const d = cancelDate.replace(/-/g, "");
    return [
      "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//WoolRadar//AntiTrap//ZH", "BEGIN:VEVENT",
      `UID:${perk.id}-${d}@woolradar`,
      `DTSTART;VALUE=DATE:${d}`, `DTEND;VALUE=DATE:${d}`,
      `SUMMARY:[防反薅提醒] ${perk.title}`,
      `DESCRIPTION:${perk.anti_trap_warning || "请检查是否需要取消自动续费"}`,
      "BEGIN:VALARM", "TRIGGER:-PT12H", "ACTION:DISPLAY", "DESCRIPTION:防反薅提醒", "END:VALARM",
      "END:VEVENT", "END:VCALENDAR",
    ].join("\r\n");
  }

  function downloadFile(name, content, mime) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([content], { type: mime }));
    a.download = name;
    document.body.appendChild(a);
    a.click();
    a.remove();
  }

  function filterPerks(baseList) {
    const q = state.query.trim().toLowerCase();
    let list = baseList.filter((p) => {
      if (state.onlyMatched && p.status !== "expired" && !isMatched(p)) return false;
      if (state.category !== "all" && p.category !== state.category) return false;
      if (state.region !== "all" && !(p.regions || []).includes(state.region)) return false;
      if (q) {
        const hay = `${p.title} ${p.summary} ${p.value_label} ${p.anti_trap_warning} ${(p.tags || []).join(" ")}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    const sRank = { expiring_soon: 0, new: 1, active: 2, expired: 3 };
    const dRank = { easy: 0, medium: 1, hard: 2 };
    list.sort((a, b) => {
      if (state.sort === "value_desc") return (b.estimated_value_usd || 0) - (a.estimated_value_usd || 0);
      if (state.sort === "difficulty_asc") return (dRank[a.difficulty] ?? 9) - (dRank[b.difficulty] ?? 9);
      const sa = sRank[a.status] ?? 9;
      const sb = sRank[b.status] ?? 9;
      if (sa !== sb) return sa - sb;
      const ma = isMatched(a) ? 0 : 1;
      const mb = isMatched(b) ? 0 : 1;
      if (ma !== mb) return ma - mb;
      return (b.hot_score || 0) - (a.hot_score || 0);
    });
    return list;
  }

  function renderTopStatsAndCounts() {
    const perks = allPerks();
    const active = perks.filter((p) => p.status !== "expired");
    const expired = perks.filter((p) => p.status === "expired");
    const matchedList = active.filter(isMatched);
    const matchedUsd = matchedList.reduce((s, p) => s + (Number(p.estimated_value_usd) || 0), 0);
    const claimedList = perks.filter((p) => state.claimedIds.includes(p.id));
    const claimedUsd = claimedList.reduce((s, p) => s + (Number(p.estimated_value_usd) || 0), 0);
    const todayPicks = active.filter((p) => p.status === "expiring_soon" || p.status === "new" || isMatched(p));

    const diff = DATA.diff || {};
    const modeMap = {
      python: "纯 Python 零成本模式",
      api: "LLM API 总结模式",
      agent: "订阅制 AI 托管模式",
    };
    const modeLabel = modeMap[(DATA.meta && DATA.meta.run_mode) || "python"] || "每日自动更新";
    const srcCount = ((DATA.meta && DATA.meta.sources) || []).length || 24;
    document.getElementById("meta-date").textContent = `${diff.current_date || ""} · ${srcCount} 源 · ${modeLabel}`;

    const aiBox = document.getElementById("ai-summary-box");
    const ai = DATA.ai_summary;
    if (aiBox && ai && (ai.headline || (ai.bullets && ai.bullets.length))) {
      const hasBullets = Boolean(ai.bullets && ai.bullets.length);
      const expanded = Boolean(renderTopStatsAndCounts._aiExpanded);
      aiBox.hidden = false;
      aiBox.innerHTML = `
        <div class="ai-summary-head">
          <span class="badge badge-new">今日精编简报</span>
          ${hasBullets ? `<button type="button" class="ai-toggle-btn" data-toggle-ai="1">${expanded ? "收起要点" : `展开 ${ai.bullets.length} 条要点 ›`}</button>` : `<span style="font-size:12px;color:var(--text-soft);">${esc(ai.generated_at || "")}</span>`}
        </div>
        ${ai.headline ? `<p class="ai-summary-headline">${esc(ai.headline)}</p>` : ""}
        ${hasBullets ? `<ul class="ai-summary-list" ${expanded ? "" : "hidden"}>${ai.bullets.map((b) => `<li>${esc(b)}</li>`).join("")}</ul>` : ""}
      `;
    } else if (aiBox) {
      aiBox.hidden = true;
    }
    document.getElementById("stat-matched").textContent = `$${Math.round(matchedUsd).toLocaleString()}`;
    document.getElementById("stat-claimed").textContent = `$${Math.round(claimedUsd).toLocaleString()}`;

    const addedToday = getTodayAddedPerks();
    const expiringToday = getExpiringTodayPerks();
    document.getElementById("cnt-today").textContent = String(todayPicks.length);
    const cntAddedEl = document.getElementById("cnt-added-today");
    if (cntAddedEl) cntAddedEl.textContent = String(addedToday.length);
    const cntExpTodayEl = document.getElementById("cnt-expiring-today");
    if (cntExpTodayEl) cntExpTodayEl.textContent = String(expiringToday.length);
    document.getElementById("cnt-all").textContent = String(active.length);
    document.getElementById("cnt-live").textContent = String(liveCandidates().length);
    const ds = diff.summary || {};
    document.getElementById("cnt-diff").textContent = String((ds.added_count || 0) + (ds.expiring_soon_count || 0) + (ds.newly_expired_count || 0) + (ds.changed_count || 0));
    document.getElementById("cnt-rem").textContent = String(Object.keys(state.reminders).length);
    document.getElementById("cnt-exp").textContent = String(expired.length);
  }

  function renderSidebar() {
    document.querySelectorAll(".nav-item, .m-tab").forEach((el) => {
      el.classList.toggle("active", el.dataset.view === state.view);
    });

    const cats = (DATA.meta && DATA.meta.categories) || {};
    const active = allPerks().filter((p) => p.status !== "expired");
    const catHtml = [
      `<button class="side-pill ${state.category === "all" ? "active" : ""}" data-cat="all" type="button"><span>全部分类</span><span>${active.length}</span></button>`,
      ...Object.entries(cats).map(([k, v]) => {
        const c = active.filter((p) => p.category === k).length;
        return `<button class="side-pill ${state.category === k ? "active" : ""}" data-cat="${esc(k)}" type="button"><span>${esc(v)}</span><span>${c}</span></button>`;
      }),
    ].join("");
    document.getElementById("cat-pills").innerHTML = catHtml;

    const regs = (DATA.meta && DATA.meta.regions) || {};
    const regHtml = [
      `<button class="chip-btn ${state.region === "all" ? "active" : ""}" data-reg="all" type="button">全部</button>`,
      ...Object.entries(regs).map(
        ([k, v]) => `<button class="chip-btn ${state.region === k ? "active" : ""}" data-reg="${esc(k)}" type="button">${esc(v)}</button>`
      ),
    ].join("");
    document.getElementById("region-pills").innerHTML = regHtml;

    const stackOpts = (DATA.meta && DATA.meta.stack_options) || [];
    document.getElementById("stack-list").innerHTML = stackOpts
      .map((opt) => {
        const on = state.stack.includes(opt.id);
        return `<label class="stack-toggle ${on ? "checked" : ""}"><input type="checkbox" data-stack="${esc(opt.id)}" ${on ? "checked" : ""} /><span>${esc(opt.label)}</span></label>`;
      })
      .join("");
    document.getElementById("toggle-only-matched").checked = state.onlyMatched;
  }

  function renderQuickFilterBar() {
    const bar = document.getElementById("quick-filter-bar");
    if (!bar) return;
    if (!PERK_LIST_VIEWS.includes(state.view)) {
      bar.hidden = true;
      bar.innerHTML = "";
      return;
    }
    const perks = allPerks();
    const active = perks.filter((p) => p.status !== "expired");
    const expired = perks.filter((p) => p.status === "expired");
    const addedToday = getTodayAddedPerks();
    const expiringToday = getExpiringTodayPerks();
    const pills = [
      { view: "today", label: "今日必薅", count: active.length, cls: "" },
      { view: "added_today", label: "今日新增", count: addedToday.length, cls: "qf-new" },
      { view: "expiring_today", label: "今日截止", count: expiringToday.length, cls: "qf-warn" },
      { view: "all", label: "全部有效", count: active.length, cls: "" },
      { view: "expired", label: "避坑失效", count: expired.length, cls: "qf-danger" },
    ];
    bar.hidden = false;
    bar.innerHTML = pills
      .map(
        (it) => `<button type="button" role="tab" aria-selected="${state.view === it.view}" class="qf-pill ${it.cls} ${state.view === it.view ? "active" : ""}" data-view="${it.view}"><span>${it.label}</span><span class="qf-pill-count">${it.count}</span></button>`
      )
      .join("");
  }

  function perkRowHtml(p) {
    const regs = (DATA.meta && DATA.meta.regions) || {};
    const matched = isMatched(p) && p.status !== "expired";
    const claimed = state.claimedIds.includes(p.id);
    const rem = state.reminders[p.id];
    const dLeft = p.expires_at ? daysUntil(p.expires_at) : null;
    const isAddedToday = todayAddedIdSet().has(p.id) && p.status !== "expired";

    let primaryBadge = statusBadge(p.status);
    if (p.status !== "expired" && dLeft !== null && dLeft <= 0) {
      primaryBadge = `<span class="badge badge-urgent">今日截止</span>`;
    } else if (p.status !== "expired" && dLeft !== null && dLeft <= 7) {
      primaryBadge = `<span class="badge badge-urgent">剩 ${dLeft} 天</span>`;
    } else if (isAddedToday) {
      primaryBadge = `<span class="badge badge-new">今日新增</span>`;
    }

    const metaParts = [];
    if (matched) metaParts.push(`<span class="row-meta-tag">匹配装备</span>`);
    const regText = (p.regions || []).map((r) => esc(regs[r] || r)).join(" / ");
    if (regText) metaParts.push(`<span>${regText}</span>`);
    metaParts.push(`<span>${esc(diffLabel(p.difficulty))}</span>`);
    if (p.anti_trap_warning) metaParts.push(`<span class="row-trap">含防坑提示</span>`);

    return `
      <article class="perk-row ${p.status === "expiring_soon" ? "is-urgent" : matched ? "is-matched" : ""} ${p.status === "expired" ? "is-expired" : ""}">
        <div class="row-val-col">
          <div class="row-val-big">${esc(p.value_label)}</div>
          <div class="badges-row">${primaryBadge}</div>
        </div>

        <div class="row-main">
          <h3 class="row-title" data-open="${esc(p.id)}">${esc(p.title)}</h3>
          <p class="row-summary">${esc(p.summary)}</p>
          <div class="row-meta">${metaParts.join(`<span>·</span>`)}</div>
        </div>

        <div class="row-actions">
          <button type="button" class="btn btn-sm btn-tinted" data-open="${esc(p.id)}">详情</button>
          ${
            p.status !== "expired"
              ? `<button type="button" class="btn btn-sm ${claimed ? "btn-claimed" : "btn-ghost"}" data-claim="${esc(p.id)}">${claimed ? "✓ 已薅" : "已薅"}</button>`
              : ""
          }
          <button type="button" class="btn btn-sm ${rem ? "btn-warn" : "btn-ghost"}" data-remind="${esc(p.id)}" title="设置防反薅取消提醒">${rem ? "⏰" : "提醒"}</button>
        </div>
      </article>
    `;
  }

  function renderMain() {
    const titleEl = document.getElementById("feed-title");
    const subEl = document.getElementById("feed-sub");
    const spotEl = document.getElementById("spotlight-strip");
    const contentEl = document.getElementById("feed-content");
    const controlsEl = document.getElementById("feed-controls");

    spotEl.innerHTML = "";
    controlsEl.style.display = PERK_LIST_VIEWS.includes(state.view) ? "flex" : "none";
    renderQuickFilterBar();

    const perks = allPerks();
    const active = perks.filter((p) => p.status !== "expired");
    const diff = DATA.diff || {};

    if (state.view === "today") {
      titleEl.textContent = "今日必薅精选";
      subEl.textContent = "优先展示即将截止与命中你已有装备的高价值权益";

      // Top 3 Spotlight Cards
      const top3 = [...active]
        .sort((a, b) => {
          const ua = a.status === "expiring_soon" ? 0 : isMatched(a) ? 1 : 2;
          const ub = b.status === "expiring_soon" ? 0 : isMatched(b) ? 1 : 2;
          if (ua !== ub) return ua - ub;
          return (b.hot_score || 0) - (a.hot_score || 0);
        })
        .slice(0, 3);

      spotEl.innerHTML = top3
        .map((p) => {
          const urgent = p.status === "expiring_soon";
          return `
          <article class="spot-card ${urgent ? "urgent" : ""}" data-open="${esc(p.id)}">
            <div class="spot-top">
              ${statusBadge(p.status)}
              <span class="spot-date">${p.expires_at ? `截止 ${esc(p.expires_at.slice(5))}` : "常驻"}</span>
            </div>
            <div class="spot-value">${esc(p.value_label)}</div>
            <h3 class="spot-title">${esc(p.title)}</h3>
            <div class="spot-foot">
              <span>${isMatched(p) ? "匹配装备" : "精选推荐"}</span>
              <span class="text-accent" style="font-weight:500;">查看详情 ›</span>
            </div>
          </article>`;
        })
        .join("");

      const filtered = filterPerks(active);
      contentEl.innerHTML = filtered.length
        ? `<div class="perk-list">${filtered.map(perkRowHtml).join("")}</div>`
        : `<div class="empty-state">当前筛选下暂无羊毛，试试在左侧放宽分类或取消「只看匹配」。</div>`;
      return;
    }

    if (state.view === "added_today") {
      const base = getTodayAddedPerks();
      const filtered = filterPerks(base);
      titleEl.textContent = `今日新增（${filtered.length}/${base.length} 条）`;
      subEl.textContent = `对比 ${diff.previous_date || "昨日"} → ${diff.current_date || "今日"} 新收录的有效羊毛`;
      contentEl.innerHTML = filtered.length
        ? `<div class="perk-list">${filtered.map(perkRowHtml).join("")}</div>`
        : `<div class="empty-state">${base.length ? "当前筛选下暂无今日新增，试试放宽左侧条件。" : "今日较昨日暂无新增有效羊毛。"}</div>`;
      return;
    }

    if (state.view === "expiring_today") {
      const base = getExpiringTodayPerks();
      const filtered = filterPerks(base);
      titleEl.textContent = `今日截止 · 最后一天（${filtered.length}/${base.length} 条）`;
      subEl.textContent = "今天就是截止日，过期即恢复原价或关闭入口";
      if (filtered.length) {
        contentEl.innerHTML = `<div class="perk-list">${filtered.map(perkRowHtml).join("")}</div>`;
      } else if (base.length) {
        contentEl.innerHTML = `<div class="empty-state">当前筛选下暂无今日截止项，试试放宽左侧条件。</div>`;
      } else {
        const upcoming = active.filter((p) => {
          if (!p.expires_at) return false;
          const d = daysUntil(p.expires_at);
          return d !== null && d > 0 && d <= 3;
        });
        const hint = upcoming.length
          ? `<p style="margin:10px 0 14px;font-size:13px;color:var(--text-muted);">未来 3 天内有 <strong>${upcoming.length}</strong> 条即将截止（如 ${esc(upcoming[0].expires_at)} 到期的「${esc(upcoming[0].title.slice(0, 26))}…」）。</p><button type="button" class="btn btn-sm btn-tinted" data-view="today">去「今日必薅」查看临期清单</button>`
          : "";
        contentEl.innerHTML = `<div class="empty-state"><div>今天暂无最后一天截止的羊毛</div>${hint}</div>`;
      }
      return;
    }

    if (state.view === "all") {
      titleEl.textContent = "全部有效羊毛";
      const filtered = filterPerks(active);
      subEl.textContent = `当前显示 ${filtered.length} 条已核验有效羊毛（已自动隐藏失效避坑项）`;
      contentEl.innerHTML = filtered.length
        ? `<div class="perk-list">${filtered.map(perkRowHtml).join("")}</div>`
        : `<div class="empty-state">没有符合条件的条目。</div>`;
      return;
    }

    if (state.view === "expired") {
      titleEl.textContent = "已失效 / 辟谣避坑库";
      subEl.textContent = "帮你过滤网上泛滥的过期攻略、关窗活动与钓鱼码，省得白忙活";
      const expired = filterPerks(perks.filter((p) => p.status === "expired"));
      contentEl.innerHTML = expired.length
        ? `<div class="perk-list">${expired.map(perkRowHtml).join("")}</div>`
        : `<div class="empty-state">暂无失效记录。</div>`;
      return;
    }

    if (state.view === "live") {
      const leads = liveCandidates();
      const statuses = (DATA.live_leads && DATA.live_leads.source_statuses) || [];
      const okSources = statuses.filter((s) => s.ok);
      const totalSrc = statuses.length || ((DATA.meta && DATA.meta.sources) || []).length || 24;
      titleEl.textContent = `今日 ${totalSrc} 源实时抓取线索池`;
      subEl.textContent = `最近采集：${(DATA.live_leads && DATA.live_leads.collected_at) || "今日"} · ${okSources.length}/${statuses.length} 个信源在线 · 点「收录」可直接加入你的主库`;

      const srcCounts = {};
      leads.forEach((c) => { srcCounts[c.source_id] = (srcCounts[c.source_id] || 0) + 1; });

      const filterBtns = [
        `<button class="chip-btn ${state.liveSource === "all" ? "active" : ""}" data-live-src="all" type="button">全部 (${leads.length})</button>`,
        ...statuses
          .filter((s) => srcCounts[s.source_id])
          .map(
            (s) => `<button class="chip-btn ${state.liveSource === s.source_id ? "active" : ""}" data-live-src="${esc(s.source_id)}" type="button">${esc(s.name.split("（")[0].split(" ")[0])} (${srcCounts[s.source_id]})</button>`
          ),
      ].join("");

      const q = state.query.trim().toLowerCase();
      const shown = leads.filter((c) => {
        if (state.liveSource !== "all" && c.source_id !== state.liveSource) return false;
        if (q && !`${c.title} ${c.snippet} ${c.source_name}`.toLowerCase().includes(q)) return false;
        return true;
      });

      contentEl.innerHTML = `
        <div class="source-filter-bar">${filterBtns}</div>
        <div class="perk-list">
          ${
            shown.length
              ? shown
                  .map(
                    (c, idx) => `
              <article class="live-card">
                <div class="live-main">
                  <div class="live-meta">
                    <span class="badge badge-new">${esc(c.source_name.split("（")[0])}</span>
                    ${c.value_hint ? `<span class="badge badge-active">${esc(c.value_hint)}</span>` : ""}
                    <span>信号分 ${c.signal_score}</span>
                    ${c.published_at ? `<span>· ${esc(c.published_at)}</span>` : ""}
                  </div>
                  <a class="live-title" href="${esc(c.url)}" target="_blank" rel="noopener noreferrer">${esc(c.title)} ↗</a>
                  <p class="live-snippet">${esc(c.snippet)}</p>
                </div>
                <div class="row-actions">
                  <button type="button" class="btn btn-sm btn-ghost" data-promote-idx="${idx}">+ 收录主库</button>
                </div>
              </article>`
                  )
                  .join("")
              : `<div class="empty-state">当前筛选下暂无线索。</div>`
          }
        </div>
      `;
      contentEl._shownLive = shown;
      return;
    }

    if (state.view === "diff") {
      const diff = DATA.diff || {};
      titleEl.textContent = `今日变化 Diff（${diff.previous_date || "昨日"} → ${diff.current_date || "今日"}）`;
      subEl.textContent = "每天只看变化，不用重复翻旧清单";
      const groups = [
        { title: "🔥 今日急薅 / 即将截止", items: diff.expiring_soon || [], fmt: (x) => `${x.value_label} · 截止 ${x.expires_at || "近期"}` },
        { title: "🆕 今日新增", items: diff.added || [], fmt: (x) => `${x.value_label} — ${x.note}` },
        { title: "🔄 权益缩水 / 状态变动", items: diff.changed || [], fmt: (x) => `${x.from_value} → ${x.to_value} — ${x.note}` },
        { title: "⚠️ 新增失效 / 辟谣", items: diff.newly_expired || [], fmt: (x) => x.note },
      ];
      contentEl.innerHTML = `<div class="diff-grid">${groups
        .map(
          (g) => `
        <div class="diff-card">
          <h3>${esc(g.title)} (${g.items.length})</h3>
          ${
            g.items.length
              ? g.items
                  .map(
                    (it) => `<div class="diff-item" data-open="${esc(it.id)}"><strong style="font-size:13px;display:block;margin-bottom:3px;">${esc(it.title)}</strong><span style="font-size:12px;color:var(--text-muted);">${esc(g.fmt(it))}</span></div>`
                  )
                  .join("")
              : `<p class="feed-sub">今日无变动</p>`
          }
        </div>`
        )
        .join("")}</div>`;
      return;
    }

    if (state.view === "reminders") {
      titleEl.textContent = "🛡️ 防反薅 · 自动续费取消提醒";
      subEl.textContent = "一键导出 .ics 日历文件，彻底防止免费试用或首年域名忘记取消被扣款";
      const byId = Object.fromEntries(perks.map((p) => [p.id, p]));
      const entries = Object.entries(state.reminders).sort((a, b) => a[1].cancelDate.localeCompare(b[1].cancelDate));
      contentEl.innerHTML = entries.length
        ? `<div class="perk-list">${entries
            .map(([id, r]) => {
              const p = byId[id] || { id, title: id, anti_trap_warning: "" };
              const left = daysUntil(r.cancelDate);
              return `
              <article class="perk-row ${left !== null && left <= 7 ? "is-urgent" : ""}">
                <div class="row-val-col">
                  <div class="row-val-big">${left <= 0 ? "今天到期" : `剩 ${left} 天`}</div>
                  <span class="badge badge-muted">取消日 ${esc(r.cancelDate)}</span>
                </div>
                <div class="row-main">
                  <h3 class="row-title" data-open="${esc(id)}">${esc(p.title)}</h3>
                  <p class="row-summary">${esc(p.anti_trap_warning || "到期前检查取消自动续费")}</p>
                </div>
                <div class="row-actions">
                  <button type="button" class="btn btn-sm btn-primary" data-export-ics="${esc(id)}">导出 .ics</button>
                  <button type="button" class="btn btn-sm btn-ghost" data-del-rem="${esc(id)}">移除</button>
                </div>
              </article>`;
            })
            .join("")}</div>`
        : `<div class="empty-state">尚未设置提醒。在任意羊毛右侧点「提醒」即可加入倒计时并导出 .ics 日历。</div>`;
    }
  }

  function openDetail(id) {
    const p = allPerks().find((x) => x.id === id);
    if (!p) return;
    const claimed = state.claimedIds.includes(p.id);
    const rem = state.reminders[p.id];

    document.getElementById("drawer-badges").innerHTML = `
      ${statusBadge(p.status)}
      <span class="badge badge-active">${esc(p.value_label)}</span>
    `;
    document.getElementById("drawer-body").innerHTML = `
      <div>
        <h2 id="drawer-title" style="margin:0 0 6px;font-size:17px;line-height:1.35;">${esc(p.title)}</h2>
        <p style="margin:0;color:var(--text-muted);font-size:13px;">${esc(p.summary)}</p>
      </div>
      ${p.anti_trap_warning ? `<div class="detail-box"><strong>⚠️ 防坑 / 防反薅：</strong>${esc(p.anti_trap_warning)}</div>` : ""}
      <div class="detail-sec">
        <h4>前置门槛</h4>
        <ul>${(p.prerequisites || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      </div>
      <div class="detail-sec">
        <h4>实操步骤</h4>
        <ol>${(p.claim_steps || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ol>
      </div>
      <div class="detail-sec">
        <h4>防反薅取消日历提醒</h4>
        <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
          <input id="d-cancel-date" type="date" value="${esc((rem && rem.cancelDate) || addDaysIso(p.default_cancel_days || 25))}" style="padding:7px 10px;border:1px solid var(--border);border-radius:8px;background:var(--surface-2);color:var(--text);" />
          <button type="button" class="btn btn-sm btn-primary" id="d-save-rem" data-id="${esc(p.id)}">保存提醒</button>
          <button type="button" class="btn btn-sm btn-ghost" id="d-export-ics" data-id="${esc(p.id)}">下载 .ics 日历</button>
        </div>
      </div>
      <p style="margin:0;font-size:12px;color:var(--text-soft);">来源：${esc(p.source_name || "手动录入")} · 核验日期：${esc(p.verified_at || "今日")}</p>
    `;
    document.getElementById("drawer-footer").innerHTML = `
      <div style="display:flex;gap:8px;">
        ${
          p.status !== "expired"
            ? `<button type="button" class="btn btn-sm ${claimed ? "btn-claimed" : "btn-primary"}" id="d-claim" data-id="${esc(p.id)}">${claimed ? "✓ 已薅" : "标记已薅"}</button>`
            : ""
        }
      </div>
      ${p.source_url ? `<a class="btn btn-sm btn-ghost" href="${esc(p.source_url)}" target="_blank" rel="noopener noreferrer">打开官方链接 ↗</a>` : ""}
    `;
    document.getElementById("drawer-backdrop").hidden = false;
  }

  function closeDetail() { document.getElementById("drawer-backdrop").hidden = true; }

  function renderAll() {
    applyTheme();
    renderTopStatsAndCounts();
    renderSidebar();
    renderMain();
  }

  function init() {
    const cats = (DATA.meta && DATA.meta.categories) || {};
    const regs = (DATA.meta && DATA.meta.regions) || {};
    const mc = document.getElementById("f-category");
    const mr = document.getElementById("f-region");
    Object.entries(cats).forEach(([k, v]) => mc.insertAdjacentHTML("beforeend", `<option value="${esc(k)}">${esc(v)}</option>`));
    Object.entries(regs).forEach(([k, v]) => mr.insertAdjacentHTML("beforeend", `<option value="${esc(k)}">${esc(v)}</option>`));

    document.getElementById("search-input").value = state.query;
    document.getElementById("sort-by").value = state.sort;

    document.getElementById("btn-theme-toggle").addEventListener("click", () => {
      state.theme = state.theme === "dark" ? "light" : "dark";
      save(); applyTheme();
    });

    document.getElementById("search-input").addEventListener("input", (e) => {
      state.query = e.target.value; save(); renderMain();
    });

    document.getElementById("sort-by").addEventListener("change", (e) => {
      state.sort = e.target.value; save(); renderMain();
    });

    document.getElementById("toggle-only-matched").addEventListener("change", (e) => {
      state.onlyMatched = e.target.checked; save(); renderMain();
    });

    document.body.addEventListener("change", (e) => {
      if (e.target.matches("[data-stack]")) {
        const id = e.target.dataset.stack;
        state.stack = e.target.checked
          ? [...new Set([...state.stack, id])]
          : state.stack.filter((x) => x !== id);
        save(); renderAll();
      }
    });

    document.body.addEventListener("click", (e) => {
      const toggleAi = e.target.closest("[data-toggle-ai]");
      if (toggleAi) {
        renderTopStatsAndCounts._aiExpanded = !renderTopStatsAndCounts._aiExpanded;
        renderTopStatsAndCounts();
        return;
      }
      const nav = e.target.closest("[data-view]");
      if (nav) {
        state.view = nav.dataset.view; save(); renderSidebar(); renderMain(); return;
      }
      const cat = e.target.closest("[data-cat]");
      if (cat) {
        state.category = cat.dataset.cat;
        if (!PERK_LIST_VIEWS.includes(state.view)) state.view = "all";
        save(); renderSidebar(); renderMain(); return;
      }
      const reg = e.target.closest("[data-reg]");
      if (reg) {
        state.region = reg.dataset.reg;
        if (!PERK_LIST_VIEWS.includes(state.view)) state.view = "all";
        save(); renderSidebar(); renderMain(); return;
      }
      const lsrc = e.target.closest("[data-live-src]");
      if (lsrc) {
        state.liveSource = lsrc.dataset.liveSrc; save(); renderMain(); return;
      }
      const prom = e.target.closest("[data-promote-idx]");
      if (prom) {
        const shown = document.getElementById("feed-content")._shownLive || [];
        const c = shown[Number(prom.dataset.promoteIdx)];
        if (c) {
          state.customPerks.unshift({
            id: `live-${Date.now()}`,
            title: c.title,
            summary: c.snippet || c.title,
            category: c.category_hint || "ai_cloud",
            perk_type: "limited_drop",
            regions: c.regions && c.regions.length ? c.regions : ["global_us"],
            value_label: c.value_hint || "限时福利",
            estimated_value_usd: 15,
            status: "new",
            difficulty: "easy",
            prerequisites: ["来自今日实时线索，请点击官方链接核对"],
            stack_triggers: [...state.stack],
            claim_steps: ["点击官方链接按页面说明领取"],
            anti_trap_warning: "实时抓取线索，操作前请核对最新条款与有效期。",
            default_cancel_days: 25,
            source_name: c.source_name,
            source_url: c.url,
            verified_at: new Date().toISOString().slice(0, 10),
            hot_score: c.signal_score || 85,
          });
          save(); renderAll();
          showToast("已收录到主羊毛库！");
        }
        return;
      }
      const open = e.target.closest("[data-open]");
      if (open) { openDetail(open.dataset.open); return; }

      const claim = e.target.closest("[data-claim]");
      if (claim) {
        const id = claim.dataset.claim;
        state.claimedIds = state.claimedIds.includes(id)
          ? state.claimedIds.filter((x) => x !== id)
          : [...state.claimedIds, id];
        save(); renderAll();
        showToast(state.claimedIds.includes(id) ? "已计入省钱战绩！" : "已取消标记");
        return;
      }
      const rem = e.target.closest("[data-remind]");
      if (rem) {
        const id = rem.dataset.remind;
        const p = allPerks().find((x) => x.id === id);
        if (!p) return;
        const dt = (state.reminders[id] && state.reminders[id].cancelDate) || addDaysIso(p.default_cancel_days || 25);
        state.reminders[id] = { cancelDate: dt };
        save(); renderAll();
        showToast(`已设防反薅提醒（${dt}）`);
        return;
      }
      const del = e.target.closest("[data-del-rem]");
      if (del) {
        delete state.reminders[del.dataset.delRem];
        save(); renderAll(); showToast("已移除提醒"); return;
      }
      const ics = e.target.closest("[data-export-ics]");
      if (ics) {
        const id = ics.dataset.exportIcs;
        const p = allPerks().find((x) => x.id === id);
        const r = state.reminders[id];
        if (p && r) { downloadFile(`woolradar-${id}.ics`, buildIcs(p, r.cancelDate), "text/calendar;charset=utf-8"); showToast("已导出 .ics 日历文件"); }
      }
    });

    document.getElementById("drawer-close").addEventListener("click", closeDetail);
    document.getElementById("drawer-backdrop").addEventListener("click", (e) => {
      if (e.target.id === "drawer-backdrop") return closeDetail();
      if (e.target.id === "d-claim") {
        const id = e.target.dataset.id;
        state.claimedIds = state.claimedIds.includes(id)
          ? state.claimedIds.filter((x) => x !== id)
          : [...state.claimedIds, id];
        save(); renderAll(); openDetail(id);
      } else if (e.target.id === "d-save-rem") {
        const id = e.target.dataset.id;
        const dt = document.getElementById("d-cancel-date").value;
        if (!dt) return;
        state.reminders[id] = { cancelDate: dt };
        save(); renderAll(); showToast(`提醒已保存：${dt}`);
      } else if (e.target.id === "d-export-ics") {
        const id = e.target.dataset.id;
        const p = allPerks().find((x) => x.id === id);
        const dt = document.getElementById("d-cancel-date").value || addDaysIso(25);
        if (p) { downloadFile(`woolradar-${id}.ics`, buildIcs(p, dt), "text/calendar;charset=utf-8"); showToast("已导出 .ics 日历文件"); }
      }
    });

    const modal = document.getElementById("modal-backdrop");
    const closeModal = () => (modal.hidden = true);
    document.getElementById("btn-add-perk").addEventListener("click", () => (modal.hidden = false));
    document.getElementById("modal-close").addEventListener("click", closeModal);
    document.getElementById("modal-cancel").addEventListener("click", closeModal);
    document.getElementById("add-perk-form").addEventListener("submit", (e) => {
      e.preventDefault();
      state.customPerks.unshift({
        id: `custom-${Date.now()}`,
        title: document.getElementById("f-title").value.trim(),
        category: document.getElementById("f-category").value,
        perk_type: "free_credit",
        regions: [document.getElementById("f-region").value],
        value_label: document.getElementById("f-value-label").value.trim(),
        estimated_value_usd: Number(document.getElementById("f-value-usd").value) || 0,
        expires_at: document.getElementById("f-expires").value || null,
        source_url: document.getElementById("f-url").value.trim(),
        summary: document.getElementById("f-summary").value.trim(),
        anti_trap_warning: document.getElementById("f-warning").value.trim() || "请核对官方规则与自动续费。",
        status: "new",
        difficulty: "easy",
        prerequisites: ["手动记录"],
        stack_triggers: [...state.stack],
        claim_steps: ["按官方说明领取"],
        verified_at: new Date().toISOString().slice(0, 10),
        hot_score: 95,
      });
      save(); e.target.reset(); closeModal(); renderAll(); showToast("已保存新羊毛！");
    });

    document.getElementById("btn-export-json").addEventListener("click", () => {
      downloadFile("wool-radar-perks.json", JSON.stringify({ date: (DATA.diff && DATA.diff.current_date) || "", perks: allPerks() }, null, 2), "application/json");
      showToast("已导出标准 JSON");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") { closeDetail(); closeModal(); }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        const input = document.getElementById("search-input");
        if (input) { input.focus(); input.select(); }
      }
    });

    renderAll();
  }

  init();
})();

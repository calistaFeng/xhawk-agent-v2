(() => {
  "use strict";

  const state = { runs: [], detail: null, selectedEvent: null, tab: "overview" };
  const el = (id) => document.getElementById(id);
  const escapeHtml = (value) => String(value ?? "")
    .replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;").replaceAll("'", "&#039;");
  const pretty = (value) => JSON.stringify(value ?? {}, null, 2);
  const statusLabel = { COMPLETED: "完成", PARTIAL: "部分完成", FAILED: "失败", TRACE_INCOMPLETE: "轨迹不完整", RUNNING: "运行中" };
  const stageLabel = { request: "请求", intent: "意图识别", plan: "任务规划", validate: "校验", agent: "Agent", semantic: "语义计划", graph_query: "图谱查询", tool: "工具调用", rule: "规则", method: "计算方法", aggregate: "聚合", answer: "最终回答" };

  function headers() {
    const token = sessionStorage.getItem("xhawk_trace_read_token") || "";
    return token ? { "X-Trace-Token": token } : {};
  }

  async function api(path) {
    const response = await fetch(path, { headers: headers() });
    if (!response.ok) throw new Error(`${response.status} ${await response.text()}`);
    return response.json();
  }

  function showToast(message) {
    el("toast").textContent = message;
    el("toast").classList.add("show");
    window.setTimeout(() => el("toast").classList.remove("show"), 1800);
  }

  function formatTime(value) {
    return value ? new Intl.DateTimeFormat("zh-CN", { dateStyle: "short", timeStyle: "medium" }).format(new Date(value)) : "-";
  }

  function formatDuration(value) {
    if (value == null) return "-";
    return value < 1000 ? `${value} ms` : `${(value / 1000).toFixed(2)} s`;
  }

  async function loadRuns() {
    const params = new URLSearchParams({ limit: "100" });
    const query = el("query").value.trim();
    const status = el("status-filter").value;
    if (query) params.set("query", query);
    if (status) params.set("status", status);
    try {
      const payload = await api(`/api/v1/traces?${params}`);
      state.runs = payload.items;
      renderRuns(payload.total);
      const pathTrace = location.pathname.split("/").filter(Boolean)[2];
      if (pathTrace && (!state.detail || state.detail.run.trace_id !== pathTrace)) await loadDetail(pathTrace);
    } catch (error) {
      el("run-list").innerHTML = `<div class="error-box">${escapeHtml(error.message)}</div>`;
    }
  }

  function renderRuns(total) {
    el("run-count").textContent = `${total} 次运行`;
    el("run-list").innerHTML = state.runs.length ? state.runs.map((run) => `
      <button class="run-item ${state.detail?.run.trace_id === run.trace_id ? "active" : ""}" data-trace-id="${escapeHtml(run.trace_id)}" type="button">
        <div class="run-row"><strong>${escapeHtml(run.intent || run.trace_id)}</strong><span class="status status-${escapeHtml(run.status)}">${escapeHtml(statusLabel[run.status] || run.status)}</span></div>
        <div class="run-query">${escapeHtml(run.user_query || "未记录用户问题")}</div>
        <div class="run-meta"><span>${escapeHtml(formatTime(run.started_at))}</span><span>${escapeHtml(formatDuration(run.duration_ms))}</span></div>
      </button>`).join("") : `<div class="panel-meta">没有匹配的运行</div>`;
    document.querySelectorAll(".run-item").forEach((button) => button.addEventListener("click", () => loadDetail(button.dataset.traceId)));
  }

  async function loadDetail(traceId) {
    try {
      state.detail = await api(`/api/v1/traces/${encodeURIComponent(traceId)}`);
      state.selectedEvent = state.detail.events.find((event) => event.status === "error") || state.detail.events[0] || null;
      state.tab = "overview";
      history.replaceState({}, "", `/internal/traces/${encodeURIComponent(traceId)}`);
      renderRuns(state.runs.length);
      renderDetail();
    } catch (error) {
      showToast(error.message);
    }
  }

  function renderDetail() {
    const { run, events } = state.detail;
    el("empty-state").classList.add("hidden");
    el("detail").classList.remove("hidden");
    el("detail-eyebrow").innerHTML = `<span class="status status-${escapeHtml(run.status)}">${escapeHtml(statusLabel[run.status] || run.status)}</span> · ${escapeHtml(run.trace_id)}`;
    el("detail-title").textContent = run.user_query || run.intent || "未记录用户问题";
    el("detail-subtitle").textContent = `${formatTime(run.started_at)} · ${formatDuration(run.duration_ms)} · ${run.event_count} 个事件`;
    el("timeline").innerHTML = events.map((event) => `
      <button class="timeline-item ${state.selectedEvent?.event_id === event.event_id ? "active" : ""} ${escapeHtml(event.status)}" data-event-id="${escapeHtml(event.event_id)}" type="button">
        <div class="timeline-title">${escapeHtml(stageLabel[event.stage] || event.stage)} · ${escapeHtml(event.name)}</div>
        <div class="timeline-meta"><span>${escapeHtml(event.source)}</span><span>${escapeHtml(formatDuration(event.duration_ms))}</span></div>
      </button>`).join("");
    document.querySelectorAll(".timeline-item").forEach((button) => button.addEventListener("click", () => {
      state.selectedEvent = events.find((event) => event.event_id === button.dataset.eventId);
      renderDetail();
    }));
    renderEvent();
    renderSummary(run, events);
  }

  function renderEvent() {
    const event = state.selectedEvent;
    if (!event) {
      el("event-heading").innerHTML = "<h2>没有阶段事件</h2>";
      el("event-content").innerHTML = "";
      return;
    }
    el("event-heading").innerHTML = `<div class="eyebrow">${escapeHtml(event.event_type)} · ${escapeHtml(event.status)}</div><h2>${escapeHtml(event.name)}</h2><p>${escapeHtml(stageLabel[event.stage] || event.stage)} · ${escapeHtml(event.source)} · ${escapeHtml(formatDuration(event.duration_ms))}</p>`;
    document.querySelectorAll(".tab").forEach((tab) => {
      tab.classList.toggle("active", tab.dataset.tab === state.tab);
      tab.onclick = () => { state.tab = tab.dataset.tab; renderEvent(); };
    });
    let content;
    if (state.tab === "input") content = codeBlock(event.input);
    else if (state.tab === "output") content = renderOutput(event.output);
    else if (state.tab === "evidence") content = renderEvidence(event);
    else if (state.tab === "raw") content = codeBlock(event);
    else content = renderOverview(event);
    el("event-content").innerHTML = content;
  }

  function codeBlock(value) { return `<pre>${escapeHtml(pretty(value))}</pre>`; }

  function renderOverview(event) {
    const statement = event.output?.statement || event.input?.statement;
    return `<div class="metric-grid">
      <div class="metric"><span>状态</span><strong>${escapeHtml(event.status)}</strong></div>
      <div class="metric"><span>来源</span><strong>${escapeHtml(event.source)}</strong></div>
      <div class="metric"><span>耗时</span><strong>${escapeHtml(formatDuration(event.duration_ms))}</strong></div>
    </div>
    ${event.error ? `<div class="error-box"><strong>${escapeHtml(event.error.type || "Error")}</strong><div>${escapeHtml(event.error.message || pretty(event.error))}</div></div>` : ""}
    ${statement ? `<div class="summary-section"><h3>审计后的 nGQL</h3><pre>${escapeHtml(statement)}</pre></div>` : ""}
    <div class="summary-section"><h3>输出摘要</h3>${renderOutput(event.output)}</div>`;
  }

  function renderOutput(output) {
    const rows = output?.rows;
    if (!Array.isArray(rows) || !rows.length) return codeBlock(output);
    const columns = [...new Set(rows.flatMap((row) => Object.keys(row)))];
    return `<table class="data-table"><thead><tr>${columns.map((column) => `<th>${escapeHtml(column)}</th>`).join("")}</tr></thead><tbody>${rows.map((row) => `<tr>${columns.map((column) => `<td>${escapeHtml(typeof row[column] === "object" ? pretty(row[column]) : row[column])}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
  }

  function renderEvidence(event) {
    return event.evidence_refs?.length ? `<ul>${event.evidence_refs.map((item) => `<li>${escapeHtml(typeof item === "object" ? pretty(item) : item)}</li>`).join("")}</ul>` : `<div class="panel-meta">当前事件没有证据引用</div>`;
  }

  function renderSummary(run, events) {
    const summary = run.summary || {};
    const agents = summary.agents || [...new Set(events.filter((event) => event.stage === "agent").map((event) => event.name))];
    const tools = summary.tools || [...new Set(events.filter((event) => event.stage === "tool").map((event) => event.name))];
    const evidence = summary.key_evidence || [];
    const missing = summary.missing_evidence || [];
    el("summary").innerHTML = `<h2 class="summary-title">${escapeHtml(run.intent || "未归一化意图")}</h2>
      <div class="summary-grid">
        <div class="summary-stat"><span>状态</span><strong>${escapeHtml(statusLabel[run.status] || run.status)}</strong></div>
        <div class="summary-stat"><span>总耗时</span><strong>${escapeHtml(formatDuration(run.duration_ms))}</strong></div>
        <div class="summary-stat"><span>Agent</span><strong>${agents.length}</strong></div>
        <div class="summary-stat"><span>工具</span><strong>${tools.length}</strong></div>
      </div>
      ${listSection("参与 Agent", agents)}${listSection("调用工具", tools)}${listSection("关键证据", evidence)}
      ${missing.length ? `<div class="warning-box"><strong>证据缺口 ${missing.length} 项</strong>${listItems(missing)}</div>` : ""}
      <div class="summary-section"><h3>关联标识</h3><div class="run-meta"><span>Dify run</span><span>${escapeHtml(run.dify_workflow_run_id || "-")}</span></div><div class="run-meta"><span>Tenant</span><span>${escapeHtml(run.tenant_id)}</span></div></div>`;
  }

  function listSection(title, items) { return items?.length ? `<div class="summary-section"><h3>${escapeHtml(title)}</h3>${listItems(items)}</div>` : ""; }
  function listItems(items) { return `<ul>${items.map((item) => `<li>${escapeHtml(typeof item === "object" ? pretty(item) : item)}</li>`).join("")}</ul>`; }

  el("query").addEventListener("input", () => window.clearTimeout(state.searchTimer) || (state.searchTimer = window.setTimeout(loadRuns, 250)));
  el("status-filter").addEventListener("change", loadRuns);
  el("refresh").addEventListener("click", loadRuns);
  el("apply-token").addEventListener("click", () => {
    sessionStorage.setItem("xhawk_trace_read_token", el("read-token").value);
    loadRuns();
  });
  el("copy-trace").addEventListener("click", async () => {
    if (!state.detail) return;
    await navigator.clipboard.writeText(state.detail.run.trace_id);
    showToast("Trace ID 已复制");
  });
  el("export-run").addEventListener("click", async () => {
    if (!state.detail) return;
    const response = await fetch(`/api/v1/traces/${encodeURIComponent(state.detail.run.trace_id)}/export`, { headers: headers() });
    if (!response.ok) return showToast(`导出失败：${response.status}`);
    const blob = await response.blob();
    const anchor = document.createElement("a");
    anchor.href = URL.createObjectURL(blob);
    anchor.download = `${state.detail.run.trace_id}.json`;
    anchor.click();
    URL.revokeObjectURL(anchor.href);
  });

  el("read-token").value = sessionStorage.getItem("xhawk_trace_read_token") || "";
  loadRuns();
})();

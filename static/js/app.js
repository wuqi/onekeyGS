const STAGE_LABELS = {
  uploading: "上传中",
  queued: "排队中",
  running: "准备中",
  extracting_frames: "抽帧",
  feature_extraction: "特征提取",
  matching: "特征匹配",
  mapping: "稀疏重建",
  undistorting: "去畸变",
  training: "3DGS训练",
  compressing: "压缩",
  completed: "已完成",
  failed: "失败",
};

const STAGE_ORDER = [
  "extracting_frames", "feature_extraction", "matching", "mapping", "undistorting", "training", "compressing"
];

let currentView = "upload";
const sseConnections = {};

function switchView(name) {
  document.querySelectorAll(".view").forEach(v => v.classList.remove("active"));
  document.querySelectorAll(".nav-link").forEach(l => l.classList.remove("active"));
  const view = document.getElementById("view-" + name);
  const link = document.querySelector(`.nav-link[data-view="${name}"]`);
  if (view) view.classList.add("active");
  if (link) link.classList.add("active");
  currentView = name;

  if (name === "tasks") loadTasks();
  if (name === "gallery") loadGallery();
}

function initRouter() {
  const hash = location.hash.slice(1) || "upload";
  switchView(hash);
  window.addEventListener("hashchange", () => {
    switchView(location.hash.slice(1) || "upload");
  });
}

document.querySelectorAll(".nav-link").forEach(link => {
  link.addEventListener("click", e => {
    e.preventDefault();
    const view = link.dataset.view;
    location.hash = view;
  });
});

// Tasks
async function loadTasks() {
  try {
    const res = await fetch("/api/tasks");
    const tasks = await res.json();
    renderTasks(tasks);
  } catch (e) {
    console.error("Failed to load tasks:", e);
  }
}

function renderTasks(tasks) {
  const container = document.getElementById("task-list");
  if (!tasks.length) {
    container.innerHTML = `
      <div class="empty-state">
        <div class="empty-state-icon">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><rect x="3" y="3" width="18" height="18" rx="2"/><path d="M3 9h18"/><path d="M9 21V9"/></svg>
        </div>
        <p>暂无任务，去上传页面创建</p>
      </div>`;
    return;
  }

  // Check if any task is running
  const runningTask = tasks.find(t => isTaskActive(t.status));
  const queuedTasks = tasks.filter(t => t.status === "queued");

  container.innerHTML = tasks.map(t => renderTaskCard(t, runningTask, queuedTasks)).join("");

  tasks.forEach(t => {
    if (isTaskActive(t.status)) connectSSE(t.id);
  });
}

function renderTaskCard(t, runningTask, queuedTasks) {
  const stageLabel = STAGE_LABELS[t.status] || t.status || "未知";
  const progressPct = Math.round((t.progress || 0) * 100);
  const isActive = isTaskActive(t.status);
  const isComplete = t.status === "completed";
  const isFailed = t.status === "failed";
  const isQueued = t.status === "queued";

  // Queue position
  let queueInfo = "";
  if (isQueued && runningTask) {
    const pos = queuedTasks.findIndex(q => q.id === t.id) + 1;
    queueInfo = `<div class="task-queue-badge">
      <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/></svg>
      排队第 ${pos} 位
    </div>`;
  }

  // Stage progress indicators
  let stageSteps = "";
  if (isActive || isComplete) {
    stageSteps = `<div style="display:flex;gap:4px;margin:8px 0">
      ${STAGE_ORDER.map(s => {
        const idx = STAGE_ORDER.indexOf(s);
        const curIdx = STAGE_ORDER.indexOf(t.stage || "");
        let cls = "background:var(--bg-hover)";
        if (isComplete || idx < curIdx) cls = "background:var(--success)";
        else if (idx === curIdx) cls = "background:var(--accent);box-shadow:0 0 8px var(--accent-glow)";
        return `<div style="flex:1;height:3px;border-radius:2px;${cls}" title="${STAGE_LABELS[s] || s}"></div>`;
      }).join("")}
    </div>`;
  }

  let detailText = "";
  if (t.progress_detail) {
    try {
      const d = JSON.parse(t.progress_detail);
      if (d.step && d.total) detailText = `Step ${d.step.toLocaleString()} / ${d.total.toLocaleString()}`;
      if (d.loss !== undefined) detailText += `  |  Loss: ${d.loss.toFixed(4)}`;
    } catch (e) {}
  }

  let actions = "";
  if (isComplete) {
    actions = `
      <button class="btn-view" onclick="openViewer('${t.id}', '${escapeAttr(t.name)}')">
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:-2px;margin-right:4px"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
        查看3D
      </button>
      <button class="btn-danger" onclick="deleteTask('${t.id}')">删除</button>
    `;
  } else if (isFailed) {
    actions = `<button class="btn-danger" onclick="deleteTask('${t.id}')">删除</button>`;
  }

  const errorLine = isFailed ? `<div style="margin-top:8px;padding:8px 12px;background:var(--error-bg);border-radius:var(--radius-sm);font-size:12px;color:var(--error);font-family:monospace;word-break:break-all">${escapeHtml((t.error_message || "").split("\n").pop())}</div>` : "";

  return `
    <div class="task-card" id="task-${t.id}">
      <div class="task-header">
        <span class="task-name">${escapeHtml(t.name)}</span>
        <div style="display:flex;align-items:center;gap:8px">
          ${queueInfo}
          <span class="task-badge badge-${t.status}">${stageLabel}</span>
        </div>
      </div>
      ${isActive ? `<div class="task-stage">${STAGE_LABELS[t.stage] || ""}</div>` : ""}
      ${stageSteps}
      <div class="task-progress">
        <div class="progress-bar">
          <div class="progress-fill ${isComplete ? "complete" : ""} ${isFailed ? "error" : ""}"
               style="width:${isFailed ? 100 : progressPct}%"></div>
        </div>
      </div>
      <div class="task-detail">${detailText}</div>
      ${errorLine}
      <div class="task-actions">${actions}</div>
    </div>
  `;
}

function isTaskActive(status) {
  return !["completed", "failed", "queued"].includes(status);
}

function connectSSE(taskId) {
  if (sseConnections[taskId]) return;
  const es = new EventSource(`/api/tasks/${taskId}/events`);
  sseConnections[taskId] = es;

  es.addEventListener("progress", e => {
    const data = JSON.parse(e.data);
    updateTaskProgress(taskId, data);
  });
  es.addEventListener("status_change", () => {
    es.close();
    delete sseConnections[taskId];
    loadTasks();
  });
  es.addEventListener("error", () => {
    es.close();
    delete sseConnections[taskId];
    loadTasks();
  });
  es.addEventListener("status", e => {
    const data = JSON.parse(e.data);
    if (data.status === "completed" || data.status === "failed") {
      es.close();
      delete sseConnections[taskId];
    }
  });
}

function updateTaskProgress(taskId, data) {
  const card = document.getElementById("task-" + taskId);
  if (!card) return;

  const fill = card.querySelector(".progress-fill");
  if (fill) fill.style.width = Math.round((data.progress || 0) * 100) + "%";

  const stage = card.querySelector(".task-stage");
  if (stage && data.stage) stage.textContent = STAGE_LABELS[data.stage] || data.stage;

  const detail = card.querySelector(".task-detail");
  if (detail && data.detail) {
    let text = "";
    if (data.detail.step) text = `Step ${data.detail.step.toLocaleString()} / ${data.detail.total.toLocaleString()}`;
    if (data.detail.loss !== undefined) text += `  |  Loss: ${data.detail.loss.toFixed(4)}`;
    detail.textContent = text;
  }
}

async function deleteTask(taskId) {
  if (!confirm("确定删除此任务及所有文件？")) return;
  try {
    await fetch(`/api/tasks/${taskId}`, { method: "DELETE" });
    if (sseConnections[taskId]) {
      sseConnections[taskId].close();
      delete sseConnections[taskId];
    }
    loadTasks();
  } catch (e) {
    alert("删除失败");
  }
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text || "";
  return div.innerHTML;
}

function escapeAttr(text) {
  return (text || "").replace(/'/g, "\\'").replace(/"/g, "&quot;");
}

// Viewer
function openViewer(taskId, name) {
  const modal = document.getElementById("viewer-modal");
  const frame = document.getElementById("viewer-frame");
  const title = document.getElementById("viewer-title");
  title.textContent = name || "3D Viewer";
  frame.src = `/api/gallery/viewer/${taskId}`;
  modal.style.display = "flex";
}

function closeViewer() {
  const modal = document.getElementById("viewer-modal");
  const frame = document.getElementById("viewer-frame");
  frame.src = "";
  modal.style.display = "none";
}

document.addEventListener("keydown", e => {
  if (e.key === "Escape") closeViewer();
});

// Init
document.addEventListener("DOMContentLoaded", initRouter);

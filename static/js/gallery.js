async function loadGallery() {
  try {
    const res = await fetch("/api/gallery");
    const items = await res.json();
    renderGallery(items);
  } catch (e) {
    console.error("Failed to load gallery:", e);
  }
}

function renderGallery(items) {
  const container = document.getElementById("gallery-grid");
  if (!items.length) {
    container.innerHTML = `
      <div class="empty-state" style="grid-column:1/-1">
        <div class="empty-state-icon">
          <svg width="48" height="48" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" opacity="0.3"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="M21 15l-5-5L5 21"/></svg>
        </div>
        <p>暂无已完成项目</p>
      </div>`;
    return;
  }

  container.innerHTML = items.map((item, i) => `
    <div class="gallery-card" style="animation-delay:${i * 0.05}s">
      <div class="gallery-thumb-wrapper" onclick="openViewer('${item.id}', '${escapeAttr(item.name)}')">
        <img class="gallery-thumb" src="${item.thumbnail_url}" alt="${escapeHtml(item.name)}"
             onerror="this.style.display='none'">
        <div class="gallery-thumb-overlay">
          <span>
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/></svg>
            查看3D
          </span>
        </div>
      </div>
      <div class="gallery-info">
        <div class="gallery-name">${escapeHtml(item.name)}</div>
        <div class="gallery-date">${formatDate(item.completed_at || item.created_at)}</div>
        <div class="gallery-actions">
          <button class="btn-view" onclick="event.stopPropagation(); openEditor('${item.id}', '${escapeAttr(item.name)}')">
            <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" style="vertical-align:-1px;margin-right:3px"><path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/><path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/></svg>
            编辑
          </button>
        </div>
      </div>
    </div>
  `).join("");
}

function formatDate(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  return d.toLocaleDateString("zh-CN") + " " + d.toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" });
}

function escapeHtml(text) {
  const div = document.createElement("div");
  div.textContent = text || "";
  return div.innerHTML;
}

function escapeAttr(text) {
  return (text || "").replace(/'/g, "\\'").replace(/"/g, "&quot;");
}

function openEditor(taskId, name) {
  window.open(`/api/gallery/editor/${taskId}`, "_blank");
}

const CHUNK_SIZE = 4 * 1024 * 1024;

function initUpload() {
  const dropZone = document.getElementById("drop-zone");
  const fileInput = document.getElementById("file-input");
  const folderInput = document.getElementById("folder-input");

  dropZone.addEventListener("dragover", e => {
    e.preventDefault();
    dropZone.classList.add("dragover");
  });
  dropZone.addEventListener("dragleave", e => {
    if (!dropZone.contains(e.relatedTarget)) dropZone.classList.remove("dragover");
  });
  dropZone.addEventListener("drop", e => {
    e.preventDefault();
    dropZone.classList.remove("dragover");
    handleDrop(e);
  });

  fileInput.addEventListener("change", e => {
    if (e.target.files.length) uploadFile(e.target.files[0]);
    e.target.value = "";
  });
  folderInput.addEventListener("change", e => {
    if (e.target.files.length) uploadFolder(Array.from(e.target.files));
    e.target.value = "";
  });
}

async function handleDrop(e) {
  const items = e.dataTransfer.items;
  if (!items || !items.length) return;

  const entry = items[0].webkitGetAsEntry ? items[0].webkitGetAsEntry() : null;

  if (entry && entry.isDirectory) {
    const files = await readDirectory(entry, "");
    uploadFolder(files);
  } else {
    const files = Array.from(e.dataTransfer.files);
    if (files.length) uploadFile(files[0]);
  }
}

async function readDirectory(entry, path) {
  const files = [];
  if (entry.isFile) {
    const file = await new Promise(resolve => entry.file(resolve));
    Object.defineProperty(file, "webkitRelativePath", { value: path + file.name });
    return [file];
  }
  if (entry.isDirectory) {
    const reader = entry.createReader();
    const entries = await new Promise(resolve => reader.readEntries(resolve));
    for (const child of entries) {
      const subFiles = await readDirectory(child, path + entry.name + "/");
      files.push(...subFiles);
    }
  }
  return files;
}

function showProgress(filename) {
  const zone = document.getElementById("drop-zone");
  const progress = document.getElementById("upload-progress");
  zone.style.display = "none";
  progress.style.display = "block";
  document.getElementById("upload-filename").textContent = filename;
  updateProgressBar(0, "准备中...");
}

function hideProgress() {
  const zone = document.getElementById("drop-zone");
  const progress = document.getElementById("upload-progress");
  zone.style.display = "block";
  progress.style.display = "none";
}

function updateProgressBar(pct, status) {
  const bar = document.getElementById("upload-bar");
  const pctText = document.getElementById("upload-percent");
  const statusText = document.getElementById("upload-status-text");
  bar.style.width = Math.round(pct * 100) + "%";
  pctText.textContent = Math.round(pct * 100) + "%";
  if (status) statusText.textContent = status;
}

async function uploadFile(file) {
  const ext = file.name.split(".").pop().toLowerCase();
  const isVideo = ["mp4", "mov", "avi", "mkv", "webm"].includes(ext);
  const isSog = ext === "sog";
  const isPly = ext === "ply";

  if (!isVideo && !isSog && !isPly) {
    alert("请上传视频 (.mp4/.mov/.avi/.mkv)、SOG 模型 (.sog)、PLY 点云 (.ply) 或图片文件夹");
    return;
  }

  const typeLabel = isSog ? "SOG 模型" : isPly ? "PLY 点云" : "视频";
  showProgress(file.name);
  updateProgressBar(0, `上传${typeLabel}中...`);

  const totalChunks = Math.ceil(file.size / CHUNK_SIZE);
  const initRes = await fetch("/api/upload/init", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: file.name,
      total_size: file.size,
      total_chunks: totalChunks,
    }),
  });
  const initData = await initRes.json();
  const task_id = initData.task_id;

  for (let i = 0; i < totalChunks; i++) {
    const chunk = file.slice(i * CHUNK_SIZE, (i + 1) * CHUNK_SIZE);
    const formData = new FormData();
    formData.append("chunk", chunk);
    formData.append("index", i);
    await fetch(`/api/upload/${task_id}/chunk`, { method: "POST", body: formData });
    updateProgressBar((i + 1) / totalChunks * 0.9, `上传中... ${i + 1}/${totalChunks} 块`);
  }

  updateProgressBar(0.95, "处理中...");
  const completeRes = await fetch(`/api/upload/${task_id}/complete`, { method: "POST" });
  const completeData = await completeRes.json();

  if (completeData.status === "completed") {
    updateProgressBar(1, "导入完成！");
    setTimeout(() => {
      hideProgress();
      location.hash = "gallery";
    }, 1200);
  } else {
    updateProgressBar(1, "上传完成！正在排队...");
    setTimeout(() => {
      hideProgress();
      location.hash = "tasks";
    }, 1200);
  }
}

async function uploadFolder(files) {
  const imageExts = ["jpg", "jpeg", "png", "bmp", "tiff", "webp"];
  const imageFiles = files.filter(f => {
    const ext = f.name.split(".").pop().toLowerCase();
    return imageExts.includes(ext);
  });

  if (!imageFiles.length) {
    alert("文件夹中未找到图片文件 (jpg/jpeg/png/bmp/tiff/webp)");
    return;
  }

  showProgress(`图片文件夹 (${imageFiles.length} 张)`);
  updateProgressBar(0, "初始化上传...");

  const initRes = await fetch("/api/upload/init", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      filename: "image_folder",
      total_size: imageFiles.reduce((s, f) => s + f.size, 0),
      total_chunks: 1,
    }),
  });
  const { task_id } = await initRes.json();

  const BATCH = 20;
  for (let i = 0; i < imageFiles.length; i += BATCH) {
    const batch = imageFiles.slice(i, i + BATCH);
    const formData = new FormData();
    const paths = [];
    batch.forEach(f => {
      formData.append("files", f);
      paths.push(f.webkitRelativePath || f.name);
    });
    formData.append("paths", JSON.stringify(paths));

    await fetch(`/api/upload/${task_id}/folder`, { method: "POST", body: formData });
    updateProgressBar(
      (i + batch.length) / imageFiles.length * 0.95,
      `上传中... ${Math.min(i + batch.length, imageFiles.length)}/${imageFiles.length} 张`
    );
  }

  updateProgressBar(1, "上传完成！正在排队...");
  setTimeout(() => {
    hideProgress();
    location.hash = "tasks";
  }, 1200);
}

document.addEventListener("DOMContentLoaded", initUpload);

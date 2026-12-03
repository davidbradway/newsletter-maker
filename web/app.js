// Page logic: manages the photo list and template, and asks the worker
// (which runs the shared Python code) to convert photos to JPEG or to create
// the Word file.

const MAX_DIMENSION = 2000;
const PHOTO_PATTERN = /\.(jpe?g|png|bmp|gif|tiff?|heic|heif)$/i;

const $ = (id) => document.getElementById(id);
const els = {
  photoInput: $("photo-input"),
  dropZone: $("drop-zone"),
  photoList: $("photo-list"),
  photoCount: $("photo-count"),
  clearPhotos: $("clear-photos"),
  templateInput: $("template-input"),
  templateName: $("template-name"),
  clearTemplate: $("clear-template"),
  downscale: $("downscale"),
  fileName: $("file-name"),
  status: $("status"),
  progress: $("progress"),
  create: $("create"),
  convert: $("convert"),
};

const state = {
  photos: [], // { key, file, url }
  template: null,
  ready: false,
  busy: false,
  finishing: "", // status shown once every photo is prepared
};

let worker = null;
let nextJobId = 1;

function setStatus(text, { error = false } = {}) {
  els.status.textContent = text;
  els.status.classList.toggle("error", error);
}

function setProgress(value, max) {
  if (value === null) {
    els.progress.hidden = true;
    return;
  }
  els.progress.hidden = false;
  if (max) {
    els.progress.max = max;
    els.progress.value = value;
  } else {
    els.progress.removeAttribute("value"); // indeterminate
  }
}

function plural(count, word) {
  return `${count} ${word}${count === 1 ? "" : "s"}`;
}

function updateControls() {
  const count = state.photos.length;
  els.photoCount.textContent = count ? plural(count, "photo") + " selected" : "None selected";
  els.clearPhotos.disabled = !count || state.busy;
  els.create.disabled = !state.ready || state.busy || !count;
  els.convert.disabled = els.create.disabled;
  els.templateName.textContent = state.template ? state.template.name : "No template";
  els.clearTemplate.hidden = !state.template;
}

// ---- Photo list -----------------------------------------------------------

function fileKey(file) {
  return [file.name, file.size, file.lastModified].join("|");
}

function addPhotos(files) {
  const known = new Set(state.photos.map((photo) => photo.key));
  let skipped = 0;
  for (const file of files) {
    const looksLikePhoto = file.type.startsWith("image/") || PHOTO_PATTERN.test(file.name);
    if (!looksLikePhoto) {
      skipped += 1;
      continue;
    }
    const key = fileKey(file);
    if (known.has(key)) continue;
    known.add(key);
    state.photos.push({ key, file, url: URL.createObjectURL(file) });
  }
  renderPhotos();
  if (skipped) setStatus(`Skipped ${plural(skipped, "file")} that ${skipped === 1 ? "is" : "are"} not a supported photo.`);
  else if (state.ready) setStatus("Ready.");
}

function removePhoto(index) {
  const [removed] = state.photos.splice(index, 1);
  URL.revokeObjectURL(removed.url);
  renderPhotos();
}

function movePhoto(index, offset) {
  const target = index + offset;
  if (target < 0 || target >= state.photos.length) return;
  const [photo] = state.photos.splice(index, 1);
  state.photos.splice(target, 0, photo);
  renderPhotos();
  // Keep keyboard focus on the moved photo's matching button.
  const selector = offset < 0 ? ".move-up" : ".move-down";
  const button = els.photoList.children[target]?.querySelector(selector);
  (button && !button.disabled ? button : els.photoList.children[target]?.querySelector(".remove"))?.focus();
}

function makeButton(className, label, title, onClick, disabled = false) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = className;
  button.textContent = label;
  button.title = title;
  button.setAttribute("aria-label", title);
  button.disabled = disabled;
  button.addEventListener("click", onClick);
  return button;
}

function renderPhotos() {
  els.photoList.replaceChildren(
    ...state.photos.map((photo, index) => {
      const item = document.createElement("li");
      item.className = "photo";

      const thumb = document.createElement("div");
      thumb.className = "thumb";
      const img = document.createElement("img");
      img.alt = "";
      img.decoding = "async";
      img.src = photo.url;
      // Most browsers cannot preview HEIC; the document builder still can.
      img.addEventListener("error", () => {
        const ext = (photo.file.name.match(/\.([^.]+)$/) || [, "photo"])[1].toUpperCase();
        thumb.replaceChildren(document.createTextNode(`${ext} (no preview)`));
      });
      thumb.append(img);

      const badge = document.createElement("span");
      badge.className = "index";
      badge.textContent = index + 1;

      const name = document.createElement("div");
      name.className = "name";
      name.textContent = photo.file.name;
      name.title = photo.file.name;

      const tools = document.createElement("div");
      tools.className = "tools";
      const label = photo.file.name;
      tools.append(
        makeButton("move-up", "←", `Move ${label} earlier`, () => movePhoto(index, -1), index === 0),
        makeButton("remove", "✕", `Remove ${label}`, () => removePhoto(index)),
        makeButton("move-down", "→", `Move ${label} later`, () => movePhoto(index, 1),
          index === state.photos.length - 1),
      );

      item.append(thumb, badge, name, tools);
      return item;
    }),
  );
  updateControls();
}

els.photoInput.addEventListener("change", () => {
  addPhotos(els.photoInput.files);
  els.photoInput.value = "";
});

els.clearPhotos.addEventListener("click", () => {
  state.photos.forEach((photo) => URL.revokeObjectURL(photo.url));
  state.photos = [];
  renderPhotos();
});

for (const type of ["dragenter", "dragover"]) {
  els.dropZone.addEventListener(type, (event) => {
    event.preventDefault();
    els.dropZone.classList.add("dragging");
  });
}
for (const type of ["dragleave", "drop"]) {
  els.dropZone.addEventListener(type, () => els.dropZone.classList.remove("dragging"));
}
els.dropZone.addEventListener("drop", (event) => {
  event.preventDefault();
  addPhotos(event.dataTransfer.files);
});
// Stop a stray drop elsewhere on the page from navigating away.
window.addEventListener("dragover", (event) => event.preventDefault());
window.addEventListener("drop", (event) => event.preventDefault());

// ---- Template -------------------------------------------------------------

els.templateInput.addEventListener("change", () => {
  const [file] = els.templateInput.files;
  els.templateInput.value = "";
  if (!file) return;
  if (!/\.docx$/i.test(file.name)) {
    setStatus("The template must be a .docx file.", { error: true });
    return;
  }
  state.template = file;
  updateControls();
});

els.clearTemplate.addEventListener("click", () => {
  state.template = null;
  updateControls();
});

// ---- Creating the document --------------------------------------------------

function outputName() {
  let name = els.fileName.value.trim().replace(/[\\/:*?"<>|]+/g, "_") || "newsletter_with_photos";
  if (!/\.docx$/i.test(name)) name += ".docx";
  return name;
}

const DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";

function download(bytes, name, type = DOCX_TYPE) {
  const blob = new Blob([bytes], { type });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

function formatSize(bytes) {
  return bytes >= 1024 * 1024
    ? `${(bytes / 1024 / 1024).toFixed(1)} MB`
    : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

const pendingJobs = new Map();

const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// Send the photos (and any extra fields) to the worker as a ``type`` job, then
// hand the result to ``onResult``. ``failure`` prefixes any error message.
async function runJob(type, extra, failure, onResult) {
  if (!state.photos.length || !state.ready || state.busy) return;
  state.busy = true;
  updateControls();
  setStatus("Reading photos…");
  setProgress(0, state.photos.length);
  try {
    const photos = await Promise.all(
      state.photos.map(async ({ file }) => ({ name: file.name, data: await file.arrayBuffer() })),
    );
    const id = nextJobId++;
    const result = new Promise((resolve, reject) => pendingJobs.set(id, { resolve, reject }));
    const transfer = photos.map((photo) => photo.data);
    if (extra.template) transfer.push(extra.template.data);
    worker.postMessage(
      { type, id, photos, maxDimension: els.downscale.checked ? MAX_DIMENSION : null, ...extra },
      transfer,
    );
    setStatus("Preparing photos…");
    await onResult(await result);
  } catch (error) {
    setStatus(`${failure}: ${error.message || error}`, { error: true });
  } finally {
    state.busy = false;
    setProgress(null);
    updateControls();
  }
}

async function createDocument() {
  const name = outputName();
  const template = state.template
    ? { name: state.template.name, data: await state.template.arrayBuffer() }
    : null;
  state.finishing = "Writing the Word document…";
  await runJob("build", { template }, "Could not create the document", (bytes) => {
    download(bytes, name);
    setStatus(`Created ${name} (${formatSize(bytes.byteLength)}). Check your downloads.`);
  });
}

async function convertPhotos() {
  state.finishing = "Saving JPEG files…";
  await runJob("convert", {}, "Could not convert the photos", async (files) => {
    let total = 0;
    for (const [index, file] of files.entries()) {
      // Browsers drop downloads that start too close together.
      if (index) await pause(250);
      download(file.data, file.name, "image/jpeg");
      total += file.data.byteLength;
    }
    setStatus(
      `Saved ${plural(files.length, "JPEG file")} (${formatSize(total)}). Check your downloads.`,
    );
  });
}

els.create.addEventListener("click", createDocument);
els.convert.addEventListener("click", convertPhotos);

// ---- Worker -----------------------------------------------------------------

async function startWorker() {
  setStatus("Loading… The first visit downloads about 20 MB; later visits are faster.");
  setProgress(0);
  let config;
  try {
    config = await fetch("config.json").then((response) => {
      if (!response.ok) throw new Error(`config.json: HTTP ${response.status}`);
      return response.json();
    });
  } catch (error) {
    setStatus(`Could not load the app configuration (${error.message}).`, { error: true });
    setProgress(null);
    return;
  }

  worker = new Worker("worker.js", { type: "module" });
  worker.addEventListener("message", ({ data }) => {
    switch (data.type) {
      case "status":
        if (!state.ready) setStatus(data.text);
        break;
      case "ready":
        state.ready = true;
        setProgress(null);
        setStatus(state.photos.length ? "Ready." : "Ready. Choose photos to begin.");
        updateControls();
        break;
      case "converting":
        setProgress(data.done, data.total);
        setStatus(`Converting HEIC photo ${data.done + 1} of ${data.total}…`);
        break;
      case "progress":
        setProgress(data.done, data.total);
        setStatus(`Prepared ${data.done} of ${plural(data.total, "photo")}…`);
        if (data.done === data.total) setStatus(state.finishing);
        break;
      case "done":
        pendingJobs.get(data.id)?.resolve(data.data);
        pendingJobs.delete(data.id);
        break;
      case "error":
        if (data.phase === "init") {
          setProgress(null);
          setStatus(`Could not start: ${data.text}. Check your connection and reload the page.`, {
            error: true,
          });
        } else {
          pendingJobs.get(data.id)?.reject(new Error(data.text));
          pendingJobs.delete(data.id);
        }
        break;
    }
  });
  worker.addEventListener("error", (event) => {
    setStatus(`Could not start: ${event.message || "the background worker failed"}.`, { error: true });
    setProgress(null);
    for (const job of pendingJobs.values()) job.reject(new Error("the background worker stopped"));
    pendingJobs.clear();
  });
  worker.postMessage({ type: "init", config });
}

updateControls();
startWorker();

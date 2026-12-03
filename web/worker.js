// Runs Pyodide (Python compiled to WebAssembly) off the main thread and calls
// the same newsletter_maker/photos.py and document.py that the desktop app uses.

const PACKAGES = ["micropip", "lxml", "pillow", "pillow-heif", "typing-extensions"];

const HEIF_PATTERN = /\.(heic|heif)$/i;

let pyodide = null;
let createNewsletter = null;
let convertPhotos = null;
let libheifUrl = null;
let libheifPromise = null;

function post(message, transfer) {
  self.postMessage(message, transfer || []);
}

function errorText(error) {
  // Python exceptions arrive with the whole traceback; the last line is the
  // "ValueError: ..." summary that is useful to a person.
  const lines = String(error && error.message ? error.message : error)
    .trim()
    .split("\n")
    .filter((line) => line.trim());
  const last = lines[lines.length - 1] || "Unknown error";
  return last.replace(/^[A-Za-z_.]*(Error|Exception): /, "");
}

async function init(config) {
  libheifUrl = config.libheifUrl ? new URL(config.libheifUrl, self.location).href : null;
  post({ type: "status", text: "Loading Python…" });
  const base = new URL(config.pyodideBase, self.location).href;
  const { loadPyodide } = await import(base + "pyodide.mjs");
  pyodide = await loadPyodide({ indexURL: base });

  post({ type: "status", text: "Loading photo and Word libraries…" });
  await pyodide.loadPackage(PACKAGES);
  const micropip = pyodide.pyimport("micropip");
  const wheels = config.wheels.map((name) => new URL("wheels/" + name, self.location).href);
  await micropip.install(wheels);

  pyodide.FS.mkdirTree("/app/newsletter_maker");
  pyodide.FS.writeFile("/app/newsletter_maker/__init__.py", "");
  for (const name of config.modules || ["photos.py", "document.py"]) {
    const response = await fetch(new URL("py/" + name, self.location));
    if (!response.ok) throw new Error(`Could not load ${name}: HTTP ${response.status}`);
    pyodide.FS.writeFile("/app/newsletter_maker/" + name, await response.text());
  }
  pyodide.runPython("import sys; sys.path.insert(0, '/app')");
  createNewsletter = pyodide.pyimport("newsletter_maker.document").create_newsletter;
  convertPhotos = pyodide.pyimport("newsletter_maker.photos").convert_photos;
  post({ type: "ready" });
}

// ---- HEIC/HEIF ----------------------------------------------------------------
// Pyodide's pillow-heif bundles libheif 1.17, which rejects or hangs on photos
// from recent iPhones (they add HDR gain maps and multi-target auxiliary
// images). Decode those with a current libheif build instead and hand Python
// a JPEG. Orientation is applied by libheif, so no EXIF is needed.

function isHeif(photo) {
  if (HEIF_PATTERN.test(photo.name)) return true;
  const head = new Uint8Array(photo.data, 0, Math.min(12, photo.data.byteLength));
  const text = String.fromCharCode(...head);
  return text.slice(4, 8) === "ftyp" && /^(heic|heix|heim|heis|hevc|hevx|mif1|msf1)$/.test(text.slice(8, 12));
}

function loadLibheif() {
  if (!libheifPromise) {
    libheifPromise = import(libheifUrl)
      .then((module) => module.default())
      .catch((error) => {
        libheifPromise = null;
        throw error;
      });
  }
  return libheifPromise;
}

async function heifToJpeg(libheif, data, maxDimension) {
  const images = new libheif.HeifDecoder().decode(new Uint8Array(data));
  try {
    if (!images.length) throw new Error("no image found in file");
    const image = images[0]; // the primary image
    const width = image.get_width();
    const height = image.get_height();
    const pixels = new ImageData(width, height);
    await new Promise((resolve, reject) =>
      image.display(pixels, (result) => (result ? resolve() : reject(new Error("could not decode")))),
    );
    const scale = maxDimension ? Math.min(1, maxDimension / Math.max(width, height)) : 1;
    const outWidth = Math.max(1, Math.round(width * scale));
    const outHeight = Math.max(1, Math.round(height * scale));
    const bitmap = await createImageBitmap(pixels, {
      resizeWidth: outWidth,
      resizeHeight: outHeight,
      resizeQuality: "high",
    });
    const canvas = new OffscreenCanvas(outWidth, outHeight);
    const context = canvas.getContext("2d");
    context.fillStyle = "#fff"; // flatten any transparency onto white, like the Python code
    context.fillRect(0, 0, outWidth, outHeight);
    context.drawImage(bitmap, 0, 0);
    bitmap.close();
    const blob = await canvas.convertToBlob({ type: "image/jpeg", quality: 0.95 });
    return await blob.arrayBuffer();
  } finally {
    for (const image of images) image.free?.();
  }
}

async function convertHeifPhotos(id, photos, maxDimension) {
  const heif = photos.filter(isHeif);
  if (!heif.length || !libheifUrl) return;
  let libheif;
  try {
    libheif = await loadLibheif();
  } catch (error) {
    // Fall back to Python's decoder, which handles older HEIC files.
    console.warn("Could not load libheif; using Pyodide's HEIC decoder.", error);
    return;
  }
  for (const [index, photo] of heif.entries()) {
    post({ type: "converting", id, done: index, total: heif.length });
    try {
      photo.data = await heifToJpeg(libheif, photo.data, maxDimension);
    } catch (error) {
      throw new Error(`Could not read photo ${photo.name}: ${error.message || error}`);
    }
  }
}

function safeName(name) {
  // Keep the original name (it appears in error messages); only strip path separators.
  return name.replace(/[\/\0]/g, "_").slice(-120) || "photo";
}

function removeTree(path) {
  const { FS } = pyodide;
  if (!FS.analyzePath(path).exists) return;
  for (const entry of FS.readdir(path)) {
    if (entry === "." || entry === "..") continue;
    const child = path + "/" + entry;
    if (FS.isDir(FS.stat(child).mode)) removeTree(child);
    else FS.unlink(child);
  }
  FS.rmdir(path);
}

// Copy the photos into Pyodide's file system, run ``task(paths, work, pyProgress)``,
// and always clean up afterwards.
async function withPhotoFiles({ id, photos, maxDimension }, task) {
  await convertHeifPhotos(id, photos, maxDimension);
  const work = "/work";
  removeTree(work);
  pyodide.FS.mkdirTree(work + "/in");
  try {
    const paths = photos.map((photo, index) => {
      // One folder per photo so identical names from different folders don't collide.
      const folder = `${work}/in/${String(index).padStart(4, "0")}`;
      pyodide.FS.mkdirTree(folder);
      const path = `${folder}/${safeName(photo.name)}`;
      pyodide.FS.writeFile(path, new Uint8Array(photo.data));
      return path;
    });
    const pyPaths = pyodide.toPy(paths);
    try {
      return task(pyPaths, work, (done, total) => post({ type: "progress", id, done, total }));
    } finally {
      pyPaths.destroy();
    }
  } finally {
    removeTree(work);
  }
}

async function build(job) {
  const bytes = await withPhotoFiles(job, (paths, work, progress) => {
    let templatePath = null;
    if (job.template) {
      templatePath = work + "/template.docx";
      pyodide.FS.writeFile(templatePath, new Uint8Array(job.template.data));
    }
    const outputPath = work + "/newsletter.docx";
    createNewsletter.callKwargs(paths, outputPath, {
      template_path: templatePath,
      max_dimension: job.maxDimension,
      progress,
    });
    return pyodide.FS.readFile(outputPath);
  });
  post({ type: "done", id: job.id, data: bytes.buffer }, [bytes.buffer]);
}

async function convert(job) {
  const files = await withPhotoFiles(job, (paths, work, progress) => {
    const written = convertPhotos.callKwargs(paths, work + "/out", {
      max_dimension: job.maxDimension,
      progress,
    });
    try {
      const files = [];
      for (const path of written) {
        const fullPath = String(path); // str() of the Python Path
        path.destroy?.();
        files.push({ name: fullPath.split("/").pop(), data: pyodide.FS.readFile(fullPath).buffer });
      }
      return files;
    } finally {
      written.destroy();
    }
  });
  post({ type: "done", id: job.id, data: files }, files.map((file) => file.data));
}

self.onmessage = async ({ data }) => {
  try {
    if (data.type === "init") await init(data.config);
    else if (data.type === "build") await build(data);
    else if (data.type === "convert") await convert(data);
  } catch (error) {
    post({ type: "error", id: data.id, phase: data.type, text: errorText(error) });
  }
};

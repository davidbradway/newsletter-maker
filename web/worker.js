// Runs Pyodide (Python compiled to WebAssembly) off the main thread and calls
// the same newsletter_maker/document.py that the desktop app uses.

const PACKAGES = ["micropip", "lxml", "pillow", "pillow-heif", "typing-extensions"];

let pyodide = null;
let createNewsletter = null;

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
  post({ type: "status", text: "Loading Python…" });
  const base = new URL(config.pyodideBase, self.location).href;
  const { loadPyodide } = await import(base + "pyodide.mjs");
  pyodide = await loadPyodide({ indexURL: base });

  post({ type: "status", text: "Loading photo and Word libraries…" });
  await pyodide.loadPackage(PACKAGES);
  const micropip = pyodide.pyimport("micropip");
  const wheels = config.wheels.map((name) => new URL("wheels/" + name, self.location).href);
  await micropip.install(wheels);

  const source = await fetch(new URL("py/document.py", self.location)).then((response) => {
    if (!response.ok) throw new Error("Could not load document.py: HTTP " + response.status);
    return response.text();
  });
  pyodide.FS.mkdirTree("/app/newsletter_maker");
  pyodide.FS.writeFile("/app/newsletter_maker/__init__.py", "");
  pyodide.FS.writeFile("/app/newsletter_maker/document.py", source);
  pyodide.runPython("import sys; sys.path.insert(0, '/app')");
  createNewsletter = pyodide.pyimport("newsletter_maker.document").create_newsletter;
  post({ type: "ready" });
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

async function build({ id, photos, template, maxDimension }) {
  const work = "/work";
  removeTree(work);
  pyodide.FS.mkdirTree(work + "/in");
  let paths;
  try {
    paths = photos.map((photo, index) => {
      // One folder per photo so identical names from different folders don't collide.
      const folder = `${work}/in/${String(index).padStart(4, "0")}`;
      pyodide.FS.mkdirTree(folder);
      const path = `${folder}/${safeName(photo.name)}`;
      pyodide.FS.writeFile(path, new Uint8Array(photo.data));
      return path;
    });
    let templatePath = null;
    if (template) {
      templatePath = work + "/template.docx";
      pyodide.FS.writeFile(templatePath, new Uint8Array(template.data));
    }

    const outputPath = work + "/newsletter.docx";
    const pyPaths = pyodide.toPy(paths);
    try {
      createNewsletter.callKwargs(pyPaths, outputPath, {
        template_path: templatePath,
        max_dimension: maxDimension,
        progress: (done, total) => post({ type: "progress", id, done, total }),
      });
    } finally {
      pyPaths.destroy();
    }
    const bytes = pyodide.FS.readFile(outputPath);
    post({ type: "done", id, data: bytes.buffer }, [bytes.buffer]);
  } finally {
    removeTree(work);
  }
}

self.onmessage = async ({ data }) => {
  try {
    if (data.type === "init") await init(data.config);
    else if (data.type === "build") await build(data);
  } catch (error) {
    post({ type: "error", id: data.id, phase: data.type, text: errorText(error) });
  }
};

"""Assemble the static web app (for GitHub Pages) into a folder.

Usage:
    python web/build_site.py                 # writes _site/, Pyodide from the CDN
    python web/build_site.py --out public
    python web/build_site.py --pyodide-dir path/to/pyodide   # self-host Pyodide

The site reuses newsletter_maker/photos.py and document.py, so the web and
desktop versions convert photos and build documents with the same code. Serve the output folder over HTTP to try
it locally, e.g. ``python -m http.server -d _site 8000``.
"""

import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys


REPO = Path(__file__).resolve().parent.parent
WEB = REPO / "web"
PYODIDE_VERSION = "0.29.5"
PYODIDE_CDN = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"
# HEIC/HEIF decoder used in the browser. Pyodide's pillow-heif bundles libheif
# 1.17, which cannot read photos from recent iPhones.
LIBHEIF_URL = "https://cdn.jsdelivr.net/npm/libheif-js@1.23.5/libheif-wasm/libheif-bundle.mjs"
# Pure-Python wheels that are not part of the Pyodide distribution.
EXTRA_WHEELS = ["python-docx==1.2.0"]
# Pyodide packages the worker loads (keep in sync with PACKAGES in worker.js).
PYODIDE_PACKAGES = ["micropip", "lxml", "pillow", "pillow-heif", "typing-extensions"]
PYODIDE_CORE_FILES = [
    "pyodide.mjs",
    "pyodide.asm.js",
    "pyodide.asm.wasm",
    "python_stdlib.zip",
    "pyodide-lock.json",
]
STATIC_FILES = ["index.html", "style.css", "app.js", "worker.js"]
# Python modules shared with the desktop app (loaded by worker.js).
PYTHON_MODULES = ["photos.py", "document.py"]


def _download_wheels(destination):
    destination.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [
            sys.executable, "-m", "pip", "download",
            "--quiet", "--no-deps", "--only-binary=:all:",
            "--dest", str(destination),
            *EXTRA_WHEELS,
        ],
        check=True,
    )
    return sorted(path.name for path in destination.glob("*.whl"))


def _copy_pyodide(source, destination):
    lock = json.loads((source / "pyodide-lock.json").read_text())
    packages = lock["packages"]
    needed, queue = set(), list(PYODIDE_PACKAGES)
    while queue:
        name = queue.pop()
        if name in needed:
            continue
        needed.add(name)
        queue.extend(packages[name]["depends"])

    destination.mkdir(parents=True, exist_ok=True)
    files = PYODIDE_CORE_FILES + [packages[name]["file_name"] for name in sorted(needed)]
    for name in files:
        shutil.copy2(source / name, destination / name)
    print(f"Copied Pyodide core and {len(needed)} packages: {', '.join(sorted(needed))}")


def build(out, pyodide_dir=None):
    out = Path(out).resolve()
    if out == REPO or REPO.is_relative_to(out):
        raise SystemExit(f"Refusing to replace {out}")
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)

    for name in STATIC_FILES:
        shutil.copy2(WEB / name, out / name)
    (out / "py").mkdir()
    for name in PYTHON_MODULES:
        shutil.copy2(REPO / "newsletter_maker" / name, out / "py" / name)
    (out / ".nojekyll").write_text("")

    wheels = _download_wheels(out / "wheels")

    if pyodide_dir:
        _copy_pyodide(Path(pyodide_dir), out / "pyodide")
        pyodide_base = "pyodide/"
    else:
        pyodide_base = PYODIDE_CDN

    config = {
        "pyodideBase": pyodide_base,
        "wheels": wheels,
        "libheifUrl": LIBHEIF_URL,
        "modules": PYTHON_MODULES,
    }
    (out / "config.json").write_text(json.dumps(config, indent=2) + "\n")
    print(f"Built site in {out}")
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", default=str(REPO / "_site"), help="output folder (default: _site)")
    parser.add_argument(
        "--pyodide-dir",
        help="folder of an extracted Pyodide release to self-host instead of using the CDN",
    )
    args = parser.parse_args()
    build(args.out, args.pyodide_dir)


if __name__ == "__main__":
    main()

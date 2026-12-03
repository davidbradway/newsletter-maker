# Newsletter Photo Maker

[![Tests](https://github.com/davidbradway/newsletter-maker/actions/workflows/tests.yml/badge.svg)](https://github.com/davidbradway/newsletter-maker/actions/workflows/tests.yml)

- **Use it in your browser:** <https://davidbradway.github.io/newsletter-maker/>
- **Download for Windows:** [NewsletterMaker.exe](https://github.com/davidbradway/newsletter-maker/releases/latest/download/NewsletterMaker.exe)
  (latest release; no Python needed)

A small app for preparing photos for a newsletter. It supports JPEG, PNG, BMP,
GIF, TIFF, HEIC, and HEIF photos, and does two things:

- **Save photos as JPEG**: writes a JPEG copy of each selected photo to your
  Downloads folder, named after the original (`IMG_1234.HEIC` becomes
  `IMG_1234.jpg`). Existing files are never overwritten; a clash gets a
  numbered name such as `IMG_1234 (2).jpg`. Handy for turning iPhone HEIC
  photos into something every program can open.
- **Create Word document** (optional): places up to eight photos on each
  gallery page in two columns and four rows. An optional `.docx` template is
  kept intact, with the photo gallery appended after its existing content.

By default, photos are shrunk to 2000 pixels on their longest edge, which keeps
files small while staying sharp in print; turn this off in the app to keep full
resolution. Photos are rotated upright and transparency is flattened onto
white. Metadata such as the camera and GPS location is not copied.

It comes in two versions that share the same Python code
(`newsletter_maker/photos.py` for photos, `newsletter_maker/document.py` for
Word):

- **Web app**: <https://davidbradway.github.io/newsletter-maker/>. Runs entirely
  in the browser using [Pyodide](https://pyodide.org) (Python compiled to
  WebAssembly), so photos are never uploaded anywhere.
- **Desktop app**: a Tkinter window, runnable from Python or as a portable
  Windows executable.

## Web app

The site is built and deployed to GitHub Pages by
`.github/workflows/pages.yml` on every push to `main`. One-time setup: in the
repository's **Settings → Pages**, set **Source** to **GitHub Actions**.

To build and try it locally:

```bash
python web/build_site.py            # writes _site/
python -m http.server -d _site 8000 # then open http://localhost:8000
```

`build_site.py` copies `web/`, `newsletter_maker/photos.py` and `document.py` into the site
and downloads the `python-docx` wheel. By default the page loads Pyodide from
the jsDelivr CDN. To self-host it instead (about 16 MB), download and extract a
Pyodide release matching `PYODIDE_VERSION` in `build_site.py` and pass
`--pyodide-dir path/to/pyodide`.

The first visit downloads about 20 MB (Python, Pillow, lxml and the HEIC
decoder); browsers cache it, so later visits start quickly. When saving
several JPEGs, the browser downloads each one separately and may ask once
whether to allow multiple downloads.

HEIC/HEIF photos are decoded in the browser with
[libheif-js](https://github.com/catdad-experiments/libheif-js) (loaded from
jsDelivr, about 2 MB, only when HEIC photos are added; see `LIBHEIF_URL` in
`build_site.py`). Pyodide's own `pillow-heif` bundles libheif 1.17, which cannot
read photos from recent iPhones.

## Run from Python

Install Python 3.10 or newer, then from this folder:

```powershell
python -m pip install .
newsletter-maker
```

Alternatively, run `python -m newsletter_maker` after installation.

## Build a portable Windows executable

GitHub Actions builds `NewsletterMaker.exe` with
`.github/workflows/windows-exe.yml`. Run it by hand from the **Actions** tab
(the exe is attached to the run as an artifact), or push a version tag such as
`v1.1.0` to attach the exe to a GitHub release.

To build it yourself, install the optional packaging dependency and build a single-file executable:

```powershell
python -m pip install ".[portable]"
python -m PyInstaller --noconfirm --onefile --windowed --name NewsletterMaker --collect-all pillow_heif launch.py
```

If you build with Anaconda/Miniconda Python, PyInstaller may miss the Tcl/Tk
DLLs, and the exe then fails with `DLL load failed while importing _tkinter`.
Add them explicitly:

```powershell
$lib = Join-Path (python -c "import sys; print(sys.base_prefix)") "Library\bin"
python -m PyInstaller --noconfirm --onefile --windowed --name NewsletterMaker --collect-all pillow_heif --add-binary "$lib\tcl86t.dll;." --add-binary "$lib\tk86t.dll;." launch.py
```

The executable is written to `dist\NewsletterMaker.exe`. Share that executable
with Windows users; they do not need a separate Python installation.

## Tests

```powershell
python -m pip install ".[test]"
python -m pytest
```

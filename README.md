# Newsletter Photo Maker

A small desktop app for inserting selected photos into a Word newsletter. It
supports JPEG, PNG, BMP, GIF, TIFF, HEIC, and HEIF photos. HEIC/HEIF images are
converted for compatibility with Word.

The app places up to eight photos on each gallery page in two columns and four
rows. An optional `.docx` template is kept intact, with the photo gallery
appended after its existing content.

## Run from Python

Install Python 3.10 or newer, then from this folder:

```powershell
python -m pip install .
newsletter-maker
```

Alternatively, run `python -m newsletter_maker` after installation.

## Build a portable Windows executable

Install the optional packaging dependency and build a single-file executable:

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

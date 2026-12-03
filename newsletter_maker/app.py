"""Tkinter interface for converting photos and creating photo newsletters."""

import os
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from zipfile import BadZipFile

from docx.image.exceptions import UnrecognizedImageError
from docx.opc.exceptions import PackageNotFoundError
from PIL import UnidentifiedImageError

from .document import create_newsletter
from .photos import DEFAULT_MAX_DIMENSION, convert_photos


PHOTO_FILETYPES = [
    ("Supported photos", "*.jpg *.jpeg *.png *.bmp *.gif *.tif *.tiff *.heic *.heif"),
    ("All files", "*.*"),
]

DOCUMENT_ERRORS = (
    OSError,
    ValueError,
    BadZipFile,
    PackageNotFoundError,
    UnrecognizedImageError,
    UnidentifiedImageError,
)


def downloads_folder():
    """Return the user's Downloads folder (following a moved one on Windows)."""
    if sys.platform == "win32":
        try:
            import ctypes
            from ctypes import wintypes
            import uuid

            class GUID(ctypes.Structure):
                _fields_ = [("data", ctypes.c_ubyte * 16)]

            folder_id = GUID()
            folder_id.data[:] = uuid.UUID("{374DE290-123F-4565-9164-39C4925E467B}").bytes_le
            path_pointer = ctypes.c_wchar_p()
            shell32 = ctypes.windll.shell32
            shell32.SHGetKnownFolderPath.argtypes = [
                ctypes.POINTER(GUID), wintypes.DWORD, wintypes.HANDLE,
                ctypes.POINTER(ctypes.c_wchar_p),
            ]
            if shell32.SHGetKnownFolderPath(ctypes.byref(folder_id), 0, None,
                                            ctypes.byref(path_pointer)) == 0:
                try:
                    return Path(path_pointer.value)
                finally:
                    ctypes.windll.ole32.CoTaskMemFree(path_pointer)
        except (AttributeError, OSError, ValueError):
            pass
    downloads = Path.home() / "Downloads"
    return downloads if downloads.is_dir() else Path.home()


def open_folder(path):
    """Show ``path`` in the system file browser, if possible."""
    try:
        if sys.platform == "win32":
            os.startfile(path)  # noqa: S606 - opening a folder the app just wrote to
        elif sys.platform == "darwin":
            os.spawnlp(os.P_NOWAIT, "open", "open", str(path))
        else:
            os.spawnlp(os.P_NOWAIT, "xdg-open", "xdg-open", str(path))
    except OSError:
        pass


class NewsletterMakerApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Newsletter Photo Maker")
        self.root.minsize(560, 560)
        self.photo_paths = []
        self.template_path = tk.StringVar()
        self.downscale = tk.BooleanVar(value=True)
        self.status = tk.StringVar(value="Select photos to begin.")
        self._build_ui()

    def _build_ui(self):
        main = ttk.Frame(self.root, padding=18)
        main.pack(fill="both", expand=True)

        ttk.Label(
            main,
            text="Newsletter Photo Maker",
            font=("TkDefaultFont", 16, "bold"),
        ).pack(anchor="w")
        ttk.Label(
            main,
            text="Save photos as JPEG files, or create a Word gallery with two columns "
            "and up to eight photos per page.",
            wraplength=500,
        ).pack(anchor="w", pady=(5, 14))

        photo_controls = ttk.Frame(main)
        photo_controls.pack(fill="x")
        ttk.Button(
            photo_controls,
            text="Select photosâ€¦",
            command=self._select_photos,
        ).pack(side="left")
        ttk.Button(
            photo_controls,
            text="Remove selected",
            command=self._remove_selected,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            photo_controls,
            text="Clear",
            command=self._clear_photos,
        ).pack(side="left", padx=(8, 0))

        list_frame = ttk.Frame(main)
        list_frame.pack(fill="both", expand=True, pady=(10, 14))
        self.photo_list = tk.Listbox(list_frame, selectmode=tk.EXTENDED, height=9)
        self.photo_list.pack(side="left", fill="both", expand=True)
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.photo_list.yview)
        scrollbar.pack(side="right", fill="y")
        self.photo_list.configure(yscrollcommand=scrollbar.set)

        ttk.Checkbutton(
            main,
            text=f"Shrink photos to {DEFAULT_MAX_DIMENSION} pixels on the longest edge "
            "(keeps files small; still sharp when printed)",
            variable=self.downscale,
        ).pack(anchor="w", pady=(0, 10))

        jpeg_controls = ttk.Frame(main)
        jpeg_controls.pack(fill="x", pady=(0, 14))
        ttk.Button(
            jpeg_controls,
            text="Save photos as JPEG",
            command=self._save_jpegs,
        ).pack(side="left")
        ttk.Label(
            jpeg_controls,
            text="Writes a JPEG copy of each photo to your Downloads folder.",
        ).pack(side="left", padx=(10, 0))

        word = ttk.LabelFrame(main, text="Word document (optional)", padding=10)
        word.pack(fill="x", pady=(0, 12))
        ttk.Label(word, text="Template (.docx); the gallery is added after its content").pack(
            anchor="w"
        )
        template_controls = ttk.Frame(word)
        template_controls.pack(fill="x", pady=(4, 10))
        ttk.Entry(template_controls, textvariable=self.template_path).pack(
            side="left", fill="x", expand=True
        )
        ttk.Button(
            template_controls,
            text="Browse…",
            command=self._select_template,
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            template_controls,
            text="Clear",
            command=lambda: self.template_path.set(""),
        ).pack(side="left", padx=(8, 0))
        ttk.Button(
            word,
            text="Create Word document…",
            command=self._create_document,
        ).pack(anchor="e")

        ttk.Label(main, textvariable=self.status).pack(anchor="w")

    def _select_photos(self):
        selected = filedialog.askopenfilenames(
            title="Select photos",
            filetypes=PHOTO_FILETYPES,
        )
        for selected_path in selected:
            path = Path(selected_path)
            if path not in self.photo_paths:
                self.photo_paths.append(path)
        self._refresh_photo_list()

    def _select_template(self):
        selected = filedialog.askopenfilename(
            title="Select a Word template",
            filetypes=[("Word documents", "*.docx")],
        )
        if selected:
            self.template_path.set(selected)

    def _remove_selected(self):
        selected_indices = set(self.photo_list.curselection())
        self.photo_paths = [
            path for index, path in enumerate(self.photo_paths) if index not in selected_indices
        ]
        self._refresh_photo_list()

    def _clear_photos(self):
        self.photo_paths.clear()
        self._refresh_photo_list()

    def _refresh_photo_list(self):
        self.photo_list.delete(0, tk.END)
        for path in self.photo_paths:
            self.photo_list.insert(tk.END, path.name)
        count = len(self.photo_paths)
        self.status.set(f"{count} photo{'s' if count != 1 else ''} selected.")

    def _max_dimension(self):
        return DEFAULT_MAX_DIMENSION if self.downscale.get() else None

    def _show_progress(self, done, total):
        self.status.set(f"Prepared {done} of {total} photo{'s' if total != 1 else ''}…")
        self.root.update_idletasks()

    def _have_photos(self):
        if not self.photo_paths:
            messagebox.showwarning("No photos selected", "Select one or more photos first.")
            return False
        return True

    def _save_jpegs(self):
        if not self._have_photos():
            return
        folder = downloads_folder()
        try:
            written = convert_photos(
                self.photo_paths,
                folder,
                max_dimension=self._max_dimension(),
                progress=self._show_progress,
            )
        except (OSError, ValueError) as error:
            messagebox.showerror("Could not save photos", str(error))
            self.status.set("Saving photos failed.")
            return

        count = len(written)
        self.status.set(f"Saved {count} JPEG{'s' if count != 1 else ''} to {folder}")
        if messagebox.askyesno(
            "Photos saved",
            f"Saved {count} JPEG file{'s' if count != 1 else ''} to:\n{folder}\n\n"
            "Open the folder?",
        ):
            open_folder(folder)

    def _create_document(self):
        if not self._have_photos():
            return

        output_path = filedialog.asksaveasfilename(
            title="Save newsletter document",
            defaultextension=".docx",
            initialfile="newsletter_with_photos.docx",
            filetypes=[("Word document", "*.docx")],
        )
        if not output_path:
            return

        try:
            created_path = create_newsletter(
                self.photo_paths,
                output_path,
                self.template_path.get() or None,
                max_dimension=self._max_dimension(),
                progress=self._show_progress,
            )
        except DOCUMENT_ERRORS as error:
            messagebox.showerror("Could not create document", str(error))
            self.status.set("Document creation failed.")
            return

        self.status.set(f"Saved {created_path.name}")
        messagebox.showinfo(
            "Newsletter created",
            f"Created the Word document:\n{created_path}",
        )


def main():
    root = tk.Tk()
    NewsletterMakerApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

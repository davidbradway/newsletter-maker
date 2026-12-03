"""Read photos (including HEIC/HEIF), shrink them, and save them as JPEG."""

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:  # pragma: no cover - HEIC support is optional
    register_heif_opener = None


# Longest edge, in pixels, of each prepared photo. At eight photos per Word
# page this is still well over 300 dpi when printed, while keeping files a
# fraction of the size of full-resolution phone photos.
DEFAULT_MAX_DIMENSION = 2000
JPEG_QUALITY = 92


def enable_heif():
    """Let Pillow open HEIC/HEIF files, if pillow-heif is installed."""
    if register_heif_opener is not None:
        register_heif_opener()


def check_photos(photo_paths):
    """Return the photos as Paths, raising if none are given or one is missing."""
    photos = [Path(path) for path in photo_paths]
    if not photos:
        raise ValueError("Select at least one photo.")
    for photo in photos:
        if not photo.is_file():
            raise FileNotFoundError(f"Photo not found: {photo}")
    return photos


def _save_as_jpeg(source, destination, max_dimension):
    with Image.open(source) as image:
        if max_dimension and image.format == "JPEG":
            # Let the JPEG decoder skip detail we will discard, saving memory.
            image.draft("RGB", (max_dimension, max_dimension))
        image = ImageOps.exif_transpose(image)
        if max_dimension:
            image.thumbnail((max_dimension, max_dimension), Image.Resampling.LANCZOS)
        if image.mode in ("RGBA", "LA") or "transparency" in image.info:
            foreground = image.convert("RGBA")
            background = Image.new("RGB", foreground.size, "white")
            background.paste(foreground, mask=foreground.getchannel("A"))
            image = background
        else:
            image = image.convert("RGB")

        width, height = image.size
        image.save(destination, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    return width, height


def prepare_photo(source, destination, max_dimension=DEFAULT_MAX_DIMENSION):
    """Save ``source`` as an upright JPEG at ``destination``; return its size.

    The longest edge is shrunk to ``max_dimension`` pixels (``None`` keeps full
    resolution); smaller photos are never enlarged. Transparency is flattened
    onto white. Raises ``ValueError`` naming the file if it cannot be read.
    """
    source = Path(source)
    try:
        return _save_as_jpeg(source, destination, max_dimension)
    except UnidentifiedImageError as error:
        raise ValueError(
            f"Could not read photo {source.name}: it is not a supported image file."
        ) from error
    except (OSError, ValueError) as error:
        raise ValueError(f"Could not read photo {source.name}: {error}") from error


def jpeg_names(photo_paths, output_dir=None):
    """Pick a distinct ``<name>.jpg`` for each photo.

    Clashes between the photos, or with files already in ``output_dir``, get a
    numbered suffix (``IMG_1 (2).jpg``) so nothing is overwritten.
    """
    taken = set()
    names = []
    for path in photo_paths:
        stem = Path(path).stem or "photo"
        candidate, number = f"{stem}.jpg", 1
        while candidate.lower() in taken or (
            output_dir is not None and (Path(output_dir) / candidate).exists()
        ):
            number += 1
            candidate = f"{stem} ({number}).jpg"
        taken.add(candidate.lower())
        names.append(candidate)
    return names


def convert_photos(
    photo_paths,
    output_dir,
    max_dimension=DEFAULT_MAX_DIMENSION,
    progress=None,
):
    """Save each photo as a JPEG in ``output_dir`` and return the new paths.

    Files are named after the originals (``IMG_1234.HEIC`` becomes
    ``IMG_1234.jpg``) without overwriting anything already there. ``progress``,
    if given, is called as ``progress(done, total)`` after each photo.
    """
    photos = check_photos(photo_paths)
    output = Path(output_dir)
    output.mkdir(parents=True, exist_ok=True)
    enable_heif()

    written = []
    for index, (source, name) in enumerate(zip(photos, jpeg_names(photos, output))):
        destination = output / name
        prepare_photo(source, destination, max_dimension)
        written.append(destination)
        if progress is not None:
            progress(index + 1, len(photos))
    return written

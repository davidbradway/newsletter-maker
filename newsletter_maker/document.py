"""Build a Word document containing a two-column photo gallery."""

import io
from pathlib import Path
import struct
import tempfile

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Emu, Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image, ImageOps, UnidentifiedImageError

try:
    from pillow_heif import register_heif_opener
except ImportError:  # pragma: no cover - HEIC support is optional
    register_heif_opener = None


PHOTOS_PER_PAGE = 8
ROWS_PER_PAGE = 4
COLUMNS = 2
# Longest edge, in pixels, of each photo stored in the document. At eight photos
# per page this is still well over 300 dpi when printed, while keeping the
# document a fraction of the size of full-resolution phone photos.
DEFAULT_MAX_DIMENSION = 2000


def _has_template_content(document):
    if document.tables:
        return True
    for paragraph in document.paragraphs:
        if paragraph.text.strip() or paragraph._p.xpath(".//w:drawing | .//w:pict"):
            return True
    return False


def _iter_boxes(data, start, end):
    """Yield (type, box_start, payload_start, box_end) for ISO-BMFF boxes."""
    position = start
    while position + 8 <= end:
        size, box_type = struct.unpack_from(">I4s", data, position)
        header = 8
        if size == 1:
            if position + 16 > end:
                return
            size = struct.unpack_from(">Q", data, position + 8)[0]
            header = 16
        elif size == 0:
            size = end - position
        if size < header or position + size > end:
            return
        yield box_type, position, position + header, position + size
        position += size


def _relax_heif_references(data):
    """Return a copy of HEIF ``data`` that older libheif versions can decode.

    Recent iPhones store auxiliary images (depth maps, mattes) and metadata
    that each refer to both the photo and its HDR gain map. libheif before
    1.18, which is what Pyodide ships, accepts only one reference there and
    rejects the whole file ("Too many auxiliary image references"). Renaming
    those references to an unknown type, without changing any sizes or
    offsets, makes libheif skip them and decode the main photo as normal.

    Returns ``None`` if ``data`` is not HEIF or nothing needed changing.
    """
    if data[4:8] != b"ftyp":
        return None
    patched = bytearray(data)
    changed = False
    for box_type, _, payload, end in _iter_boxes(patched, 0, len(patched)):
        if box_type != b"meta":
            continue
        # "meta" is a full box: skip its version and flags.
        for child_type, _, child_payload, child_end in _iter_boxes(patched, payload + 4, end):
            if child_type != b"iref":
                continue
            id_size = 2 if patched[child_payload] == 0 else 4
            for ref_type, ref_start, ref_payload, ref_end in _iter_boxes(
                patched, child_payload + 4, child_end
            ):
                count_at = ref_payload + id_size
                if ref_type not in (b"auxl", b"cdsc") or count_at + 2 > ref_end:
                    continue
                if struct.unpack_from(">H", patched, count_at)[0] > 1:
                    patched[ref_start + 4 : ref_start + 8] = b"skip"
                    changed = True
    return bytes(patched) if changed else None


def _open_image(source):
    try:
        return Image.open(source)
    except UnidentifiedImageError:
        relaxed = _relax_heif_references(Path(source).read_bytes())
        if relaxed is None:
            raise
        return Image.open(io.BytesIO(relaxed))


def _prepare_photo(source, destination, max_dimension=DEFAULT_MAX_DIMENSION):
    with _open_image(source) as image:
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
        image.save(destination, format="JPEG", quality=92, optimize=True)
    return width, height


def _remove_table_borders(table):
    borders = table._tbl.tblPr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        table._tbl.tblPr.append(borders)

    for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
        tag = qn(f"w:{edge}")
        border = borders.find(tag)
        if border is None:
            border = OxmlElement(f"w:{edge}")
            borders.append(border)
        border.set(qn("w:val"), "nil")


def _add_gallery_page(document, photos, column_width, max_image_height):
    table = document.add_table(rows=ROWS_PER_PAGE, cols=COLUMNS)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    _remove_table_borders(table)

    for column in table.columns:
        column.width = column_width

    for index, (photo_path, dimensions) in enumerate(photos):
        row_index, column_index = divmod(index, COLUMNS)
        cell = table.cell(row_index, column_index)
        cell.width = column_width
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER

        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_before = Pt(3)
        paragraph.paragraph_format.space_after = Pt(3)
        paragraph.paragraph_format.keep_together = True

        source_width, source_height = dimensions
        max_width = column_width - Inches(0.25)
        scale = min(max_width / source_width, max_image_height / source_height)
        image_width = max(1, int(source_width * scale))
        image_height = max(1, int(source_height * scale))
        paragraph.add_run().add_picture(
            str(photo_path),
            width=Emu(image_width),
            height=Emu(image_height),
        )

    for row in table.rows:
        row_properties = row._tr.get_or_add_trPr()
        row_properties.append(OxmlElement("w:cantSplit"))


def create_newsletter(
    photo_paths,
    output_path,
    template_path=None,
    max_dimension=DEFAULT_MAX_DIMENSION,
    progress=None,
):
    """Create a DOCX with up to eight selected photos on each gallery page.

    Photos are downscaled so their longest edge is at most ``max_dimension``
    pixels; pass ``None`` to keep full resolution. ``progress``, if given, is
    called as ``progress(done, total)`` after each photo is prepared.
    """
    photos = [Path(path) for path in photo_paths]
    if not photos:
        raise ValueError("Select at least one photo.")
    for photo in photos:
        if not photo.is_file():
            raise FileNotFoundError(f"Photo not found: {photo}")

    output = Path(output_path)
    if output.suffix.lower() != ".docx":
        raise ValueError("The output file must have a .docx extension.")

    if template_path:
        template = Path(template_path)
        if not template.is_file():
            raise FileNotFoundError(f"Template not found: {template}")
        if template.suffix.lower() != ".docx":
            raise ValueError("The template must be a .docx file.")
        document = Document(str(template))
        needs_page_break = _has_template_content(document)
    else:
        document = Document()
        needs_page_break = False

    if register_heif_opener is not None:
        register_heif_opener()
    section = document.sections[-1]
    available_width = section.page_width - section.left_margin - section.right_margin
    available_height = section.page_height - section.top_margin - section.bottom_margin
    column_width = available_width // COLUMNS
    max_image_height = available_height // ROWS_PER_PAGE - Inches(0.45)
    if column_width <= Inches(0.25) or max_image_height <= 0:
        raise ValueError("The document page margins leave too little room for photos.")

    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="newsletter_maker_") as temporary_directory:
        prepared_photos = []
        for index, source in enumerate(photos):
            prepared_path = Path(temporary_directory) / f"photo_{index:04d}.jpg"
            try:
                dimensions = _prepare_photo(source, prepared_path, max_dimension)
            except UnidentifiedImageError as error:
                raise ValueError(
                    f"Could not read photo {source.name}: it is not a supported image file."
                ) from error
            except (OSError, ValueError) as error:
                raise ValueError(f"Could not read photo {source.name}: {error}") from error
            prepared_photos.append((prepared_path, dimensions))
            if progress is not None:
                progress(index + 1, len(photos))

        for page_index, start in enumerate(range(0, len(prepared_photos), PHOTOS_PER_PAGE)):
            if needs_page_break or page_index:
                document.add_page_break()
            page_photos = prepared_photos[start : start + PHOTOS_PER_PAGE]
            _add_gallery_page(
                document,
                page_photos,
                column_width,
                max_image_height,
            )

        document.save(str(output))

    return output

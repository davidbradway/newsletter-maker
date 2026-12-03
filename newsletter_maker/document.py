"""Build a Word document containing a two-column photo gallery."""

from pathlib import Path
import tempfile

from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Emu, Inches, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

from .photos import DEFAULT_MAX_DIMENSION, check_photos, enable_heif, prepare_photo


PHOTOS_PER_PAGE = 8
ROWS_PER_PAGE = 4
COLUMNS = 2


def _has_template_content(document):
    if document.tables:
        return True
    for paragraph in document.paragraphs:
        if paragraph.text.strip() or paragraph._p.xpath(".//w:drawing | .//w:pict"):
            return True
    return False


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
    photos = check_photos(photo_paths)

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

    enable_heif()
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
            dimensions = prepare_photo(source, prepared_path, max_dimension)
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

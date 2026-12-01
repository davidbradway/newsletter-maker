from pathlib import Path

from docx import Document
from PIL import Image
from pillow_heif import register_heif_opener

from newsletter_maker.document import create_newsletter


def _write_photos(folder: Path, count: int):
    paths = []
    for index in range(count):
        path = folder / f"photo_{index}.png"
        Image.new("RGB", (640, 480), (index * 15 % 255, 80, 120)).save(path)
        paths.append(path)
    return paths


def test_creates_two_column_pages_of_up_to_eight_photos(tmp_path):
    photos = _write_photos(tmp_path, 9)
    template_path = tmp_path / "template.docx"
    template = Document()
    template.add_paragraph("Newsletter introduction")
    template.save(template_path)

    output_path = tmp_path / "newsletter.docx"
    create_newsletter(photos, output_path, template_path)

    result = Document(output_path)
    assert result.paragraphs[0].text == "Newsletter introduction"
    assert len(result.tables) == 2
    assert all(len(table.rows) == 4 and len(table.columns) == 2 for table in result.tables)
    assert len(result.inline_shapes) == 9


def test_creates_document_without_template(tmp_path):
    photos = _write_photos(tmp_path, 1)
    output_path = tmp_path / "newsletter.docx"

    create_newsletter(photos, output_path)

    result = Document(output_path)
    assert len(result.tables) == 1
    assert len(result.inline_shapes) == 1


def test_inserts_heic_photos(tmp_path):
    register_heif_opener()
    photo_path = tmp_path / "phone_photo.heic"
    Image.new("RGB", (640, 480), (30, 80, 120)).save(photo_path, format="HEIF")
    output_path = tmp_path / "newsletter.docx"

    create_newsletter([photo_path], output_path)

    assert len(Document(output_path).inline_shapes) == 1

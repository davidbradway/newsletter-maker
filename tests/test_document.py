from io import BytesIO
from pathlib import Path

import pytest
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


def _embedded_image_sizes(docx_path):
    result = Document(docx_path)
    sizes = []
    for shape in result.inline_shapes:
        blip = shape._inline.graphic.graphicData.pic.blipFill.blip
        image_part = result.part.related_parts[blip.embed]
        with Image.open(BytesIO(image_part.blob)) as image:
            sizes.append(image.size)
    return sizes


def test_downscales_large_photos(tmp_path):
    photo_path = tmp_path / "large.jpg"
    Image.new("RGB", (4032, 3024), (200, 120, 40)).save(photo_path)
    output_path = tmp_path / "newsletter.docx"

    create_newsletter([photo_path], output_path)

    assert _embedded_image_sizes(output_path) == [(2000, 1500)]


def test_downscaling_can_be_disabled(tmp_path):
    photo_path = tmp_path / "large.png"
    Image.new("RGB", (2400, 1200), (200, 120, 40)).save(photo_path)
    output_path = tmp_path / "newsletter.docx"

    create_newsletter([photo_path], output_path, max_dimension=None)

    assert _embedded_image_sizes(output_path) == [(2400, 1200)]


def test_small_photos_are_not_enlarged(tmp_path):
    photos = _write_photos(tmp_path, 1)
    output_path = tmp_path / "newsletter.docx"

    create_newsletter(photos, output_path)

    assert _embedded_image_sizes(output_path) == [(640, 480)]


def test_reports_progress(tmp_path):
    photos = _write_photos(tmp_path, 3)
    calls = []

    create_newsletter(photos, tmp_path / "newsletter.docx", progress=lambda *args: calls.append(args))

    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_unreadable_photo_names_the_file(tmp_path):
    bad_photo = tmp_path / "not_a_photo.jpg"
    bad_photo.write_text("hello")

    with pytest.raises(ValueError, match="not_a_photo.jpg: it is not a supported image file"):
        create_newsletter([bad_photo], tmp_path / "newsletter.docx")

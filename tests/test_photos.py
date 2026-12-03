from pathlib import Path

import pytest
from PIL import Image
from pillow_heif import register_heif_opener

from newsletter_maker.photos import convert_photos, jpeg_names


def _jpeg_size(path: Path):
    with Image.open(path) as image:
        assert image.format == "JPEG"
        return image.size


def test_converts_heic_to_jpeg(tmp_path):
    register_heif_opener()
    source = tmp_path / "IMG_0001.HEIC"
    Image.new("RGB", (640, 480), (30, 80, 120)).save(source, format="HEIF")
    out = tmp_path / "out"

    written = convert_photos([source], out)

    assert written == [out / "IMG_0001.jpg"]
    assert _jpeg_size(written[0]) == (640, 480)


def test_shrinks_large_photos_by_default(tmp_path):
    source = tmp_path / "large.png"
    Image.new("RGB", (4032, 3024), (200, 120, 40)).save(source)

    [written] = convert_photos([source], tmp_path / "out")

    assert _jpeg_size(written) == (2000, 1500)


def test_shrinking_can_be_disabled(tmp_path):
    source = tmp_path / "large.png"
    Image.new("RGB", (2400, 1200), (200, 120, 40)).save(source)

    [written] = convert_photos([source], tmp_path / "out", max_dimension=None)

    assert _jpeg_size(written) == (2400, 1200)


def test_flattens_transparency_onto_white(tmp_path):
    source = tmp_path / "clear.png"
    Image.new("RGBA", (10, 10), (0, 0, 0, 0)).save(source)

    [written] = convert_photos([source], tmp_path / "out")

    with Image.open(written) as image:
        assert image.mode == "RGB"
        assert all(channel > 245 for channel in image.getpixel((5, 5)))


def test_never_overwrites_existing_files(tmp_path):
    first = tmp_path / "a" / "beach.png"
    second = tmp_path / "b" / "beach.jpg"
    for path in (first, second):
        path.parent.mkdir()
        Image.new("RGB", (20, 20), "blue").save(path)
    out = tmp_path / "out"
    out.mkdir()
    (out / "beach.jpg").write_text("keep me")

    written = convert_photos([first, second], out)

    assert [path.name for path in written] == ["beach (2).jpg", "beach (3).jpg"]
    assert (out / "beach.jpg").read_text() == "keep me"


def test_jpeg_names_are_unique_ignoring_case():
    assert jpeg_names(["x/IMG.heic", "y/img.HEIC", "z/other.png"]) == [
        "IMG.jpg",
        "img (2).jpg",
        "other.jpg",
    ]


def test_reports_progress(tmp_path):
    sources = []
    for index in range(3):
        path = tmp_path / f"photo_{index}.png"
        Image.new("RGB", (20, 20), "red").save(path)
        sources.append(path)
    calls = []

    convert_photos(sources, tmp_path / "out", progress=lambda *args: calls.append(args))

    assert calls == [(1, 3), (2, 3), (3, 3)]


def test_unreadable_photo_names_the_file(tmp_path):
    bad = tmp_path / "not_a_photo.heic"
    bad.write_text("hello")

    with pytest.raises(ValueError, match="not_a_photo.heic: it is not a supported image file"):
        convert_photos([bad], tmp_path / "out")


def test_requires_at_least_one_photo(tmp_path):
    with pytest.raises(ValueError, match="at least one photo"):
        convert_photos([], tmp_path / "out")

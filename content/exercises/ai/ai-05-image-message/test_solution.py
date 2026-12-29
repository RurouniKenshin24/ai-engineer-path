import base64

import pytest
from solution import (
    MAX_EDGE,
    PATCH,
    ImageTooLarge,
    UnsupportedImage,
    estimate_image_tokens,
    image_part,
    media_type,
)

# No image files and no image library: each "image" is a few bytes built here, a real
# signature followed by filler, which is all that type detection looks at.

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
PNG = PNG_SIGNATURE + b"\x00\x00\x00\rIHDR" + b"\x00" * 17
JPEG_JFIF = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00"
JPEG_EXIF = b"\xff\xd8\xff\xe1\x00\x18Exif\x00\x00"
GIF87 = b"GIF87a\x01\x00\x01\x00\x80\x00\x00"
GIF89 = b"GIF89a\x01\x00\x01\x00\x80\x00\x00"
WEBP_LOSSY = b"RIFF\x24\x00\x00\x00WEBPVP8 \x18\x00\x00\x00"
WEBP_LOSSLESS = b"RIFF\x1a\x00\x00\x00WEBPVP8L\x0d\x00\x00\x00"


def test_constants_are_as_given():
    assert MAX_EDGE == 1024, "keep the starter's MAX_EDGE: the tests use 1024"
    assert PATCH == 32, "keep the starter's PATCH: the tests use 32"


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (PNG, "image/png"),
        (PNG_SIGNATURE, "image/png"),
        (JPEG_JFIF, "image/jpeg"),
        (JPEG_EXIF, "image/jpeg"),
        (b"\xff\xd8\xff", "image/jpeg"),
        (GIF87, "image/gif"),
        (GIF89, "image/gif"),
        (b"GIF89a", "image/gif"),
        (WEBP_LOSSY, "image/webp"),
        (WEBP_LOSSLESS, "image/webp"),
        (b"RIFF\xff\xff\xff\xffWEBP", "image/webp"),
    ],
    ids=[
        "png",
        "png-signature-only",
        "jpeg-jfif",
        "jpeg-exif",
        "jpeg-three-bytes",
        "gif87a",
        "gif89a",
        "gif-header-only",
        "webp-lossy",
        "webp-lossless",
        "webp-any-size-field",
    ],
)
def test_detects_each_supported_type_from_its_first_bytes(data, expected):
    assert media_type(data) == expected


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\x89PNG",
        b"\x89PNG\n\x1a\n\x00",
        b"\x00" + PNG,
        b"\xff\xd8",
        b"\xff\xd8\x00\xe0",
        b"GIF89",
        b"GIF88a\x01\x00",
        b"gif89a\x01\x00",
        b"RIFF\x24\x00\x00\x00WAVEfmt ",
        b"RIFF\x24\x00\x00\x00AVI LIST",
        b"RIFF\x24\x00\x00\x00WEB",
        b"RIFFWEBPVP8 \x18\x00\x00\x00",
        b"RIFX\x24\x00\x00\x00WEBPVP8 ",
        b"BM\x36\x00\x0c\x00\x00\x00",
        b"%PDF-1.7\n",
        b"\x00\x00\x00\x18ftypheic\x00\x00",
        b"<svg xmlns='http://www.w3.org/2000/svg'/>",
        b"PNG image",
    ],
    ids=[
        "empty",
        "png-cut-short",
        "png-with-line-ending-changed",
        "png-signature-not-at-start",
        "jpeg-two-bytes",
        "jpeg-without-third-ff",
        "gif-cut-short",
        "gif-unknown-version",
        "gif-lower-case",
        "riff-wav-audio",
        "riff-avi-video",
        "riff-cut-short",
        "webp-at-wrong-offset",
        "rifx-not-riff",
        "bmp",
        "pdf",
        "heic",
        "svg",
        "text",
    ],
)
def test_rejects_other_formats_and_truncated_signatures(data):
    with pytest.raises(UnsupportedImage):
        media_type(data)


def test_image_part_holds_the_type_and_the_base64_text():
    data = b"\xff\xd8\xff" + b"\xfb\xef\xbe" + b"\xff\xff\xff"
    part = image_part(data, max_bytes=1_000)
    assert part == {"type": "image", "media_type": "image/jpeg", "data": "/9j/++++////"}, (
        "use standard base64, whose alphabet has + and /, not the URL-safe - and _"
    )
    assert isinstance(part["data"], str), "data must be text (str), not bytes"


def test_image_part_encodes_long_data_on_one_line():
    data = PNG + bytes(range(256)) + b"\x00" * 11  # 300 bytes
    part = image_part(data, max_bytes=1_000)
    assert part["media_type"] == "image/png"
    assert "\n" not in part["data"], "the base64 text must have no line breaks"
    assert len(part["data"]) == 400, "300 bytes take 400 characters of base64"
    assert base64.b64decode(part["data"]) == data, "decoding data must give the bytes back"
    assert image_part(GIF89, max_bytes=1_000)["data"] == "R0lGODlhAQABAIAAAA=="
    assert image_part(WEBP_LOSSY, max_bytes=1_000)["media_type"] == "image/webp"


def test_size_limit_applies_to_the_encoded_text():
    data = PNG + bytes(range(256)) + b"\x00" * 11  # 300 bytes, 400 once encoded
    assert len(image_part(data, max_bytes=400)["data"]) == 400, "exactly at the limit is allowed"

    with pytest.raises(ImageTooLarge) as caught:
        image_part(data, max_bytes=399)
    assert (caught.value.size, caught.value.limit) == (400, 399), (
        "raise ImageTooLarge(size, limit) with the encoded length and the limit"
    )

    with pytest.raises(ImageTooLarge) as caught:
        image_part(data, max_bytes=300)
    assert caught.value.size == 400, (
        "the raw bytes fit in 300, but the base64 text that is sent takes 400"
    )
    assert isinstance(caught.value, ValueError)


def test_type_is_checked_before_size():
    with pytest.raises(UnsupportedImage):
        image_part(b"%PDF-1.7\n" + b"\x00" * 100, max_bytes=4)
    with pytest.raises(UnsupportedImage):
        image_part(b"", max_bytes=1)


@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [
        (1, 1, 1),
        (32, 32, 1),
        (33, 32, 2),
        (33, 33, 4),
        (100, 50, 8),
        (50, 100, 8),
        (64, 1000, 64),
        (1024, 1024, 1024),
        (1024, 500, 512),
    ],
)
def test_counts_every_started_patch_in_small_images(width, height, expected):
    assert estimate_image_tokens(width, height) == expected, (
        f"{width}x{height} is not scaled; it covers {expected} patches of {PATCH}x{PATCH}"
    )


@pytest.mark.parametrize(
    ("width", "height", "expected", "scaled"),
    [
        (1025, 1025, 1024, "1024x1024"),
        (4000, 3000, 768, "1024x768"),
        (3000, 4000, 768, "768x1024"),
        (1920, 1080, 576, "1024x576"),
        (2048, 100, 64, "1024x50"),
        (3000, 1502, 512, "1024x512 (512.68 rounds down)"),
        (1502, 3000, 512, "512x1024 (512.68 rounds down)"),
        (5000, 3, 32, "1024x1 (never below 1 pixel)"),
        (1, 99_999, 32, "1x1024 (never below 1 pixel)"),
    ],
)
def test_scales_large_images_down_to_max_edge_first(width, height, expected, scaled):
    assert estimate_image_tokens(width, height) == expected, (
        f"{width}x{height} should be scaled to {scaled} and cost {expected}"
    )


@pytest.mark.parametrize(("width", "height"), [(0, 10), (10, 0), (-5, 10), (10, -1), (0, 0)])
def test_rejects_sizes_below_one_pixel(width, height):
    with pytest.raises(ValueError):
        estimate_image_tokens(width, height)

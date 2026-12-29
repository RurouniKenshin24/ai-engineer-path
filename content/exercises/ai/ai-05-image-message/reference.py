import base64
import math

# Given: the numbers of the illustrative token formula, and the two errors the tests catch.
# Keep them as they are.

MAX_EDGE = 1024  # pixels: an image whose longer side is bigger is scaled down to this
PATCH = 32  # pixels: every started PATCH x PATCH square of the image costs one token


class UnsupportedImage(ValueError):
    """The bytes do not start with a PNG, JPEG, GIF or WebP signature."""


class ImageTooLarge(ValueError):
    """The image's base64 text is longer than the size limit.

    size is the length of the base64 text, and limit is the most that was allowed.
    """

    def __init__(self, size: int, limit: int) -> None:
        super().__init__(f"the encoded image takes {size:,} bytes; the limit is {limit:,}")
        self.size = size
        self.limit = limit


_PREFIXES = (
    (b"\x89PNG\r\n\x1a\n", "image/png"),
    (b"\xff\xd8\xff", "image/jpeg"),
    (b"GIF87a", "image/gif"),
    (b"GIF89a", "image/gif"),
)


def media_type(data: bytes) -> str:
    """Return the image's media type, read from its first bytes, never from a file name.

    - "image/png": the 8 bytes 89 50 4E 47 0D 0A 1A 0A (b"\\x89PNG\\r\\n\\x1a\\n").
    - "image/jpeg": the 3 bytes FF D8 FF.
    - "image/gif": the ASCII text "GIF87a" or "GIF89a".
    - "image/webp": the ASCII text "RIFF", then any 4 bytes, then "WEBP".

    The signature must start at the first byte and match exactly. Raise UnsupportedImage for
    anything else, including data too short to hold a whole signature.
    """
    for prefix, kind in _PREFIXES:
        if data.startswith(prefix):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    raise UnsupportedImage(f"not a PNG, JPEG, GIF or WebP image: starts {data[:12]!r}")


def image_part(data: bytes, max_bytes: int) -> dict[str, str]:
    """Return a provider-neutral image part: {"type": "image", "media_type": ..., "data": ...}.

    media_type is media_type(data). data is the bytes in standard base64 (the alphabet with
    + and /, padded with =) as one str with no line breaks. Check the type first: raise
    UnsupportedImage as media_type does. Then, if the base64 text is longer than max_bytes,
    raise ImageTooLarge(size, max_bytes), where size is the text's length. Text exactly
    max_bytes long is allowed.
    """
    kind = media_type(data)
    text = base64.b64encode(data).decode("ascii")
    if len(text) > max_bytes:
        raise ImageTooLarge(len(text), max_bytes)
    return {"type": "image", "media_type": kind, "data": text}


def estimate_image_tokens(width: int, height: int) -> int:
    """Return the illustrative token cost of a width x height image.

    1. Raise ValueError if width or height is less than 1.
    2. If the longer side is over MAX_EDGE, scale the image down, keeping its shape: the
       longer side becomes MAX_EDGE, and the shorter side becomes shorter * MAX_EDGE /
       longer, rounded down to a whole pixel but never below 1. Never scale up.
    3. Return ceil(width / PATCH) * ceil(height / PATCH) for the (scaled) size.
    """
    if width < 1 or height < 1:
        raise ValueError(f"an image needs at least 1x1 pixels, not {width}x{height}")
    longer = max(width, height)
    if longer > MAX_EDGE:
        width = max(1, width * MAX_EDGE // longer)
        height = max(1, height * MAX_EDGE // longer)
    return math.ceil(width / PATCH) * math.ceil(height / PATCH)

# Image message

Your team's expense app lets people photograph a receipt, and a vision model reads the merchant,
the date and the total from the picture. People upload whatever their phone or laptop gives
them: JPEGs, PNG screenshots, a PDF, an iPhone HEIC photo renamed to `.jpg`. The model's API
accepts only some formats, limits the size of each image and charges tokens for every one, so
a bad upload costs a failed request or a surprise on the bill. Before the call, the app should
check what the bytes really are, refuse anything it can't send, keep within the size limit,
and estimate what the image will cost.

A file name or the `Content-Type` a browser sends can be wrong. The bytes can't lie in the same
way: each image format begins with a fixed signature, its "magic bytes".

## Task

The starter gives you `MAX_EDGE`, `PATCH` and two exception classes, `UnsupportedImage` and
`ImageTooLarge`, both subclasses of `ValueError`. Use them as they are.

Write `media_type(data)`. It returns the media type of the image in `data` (a `bytes` object),
read from its first bytes:

- `"image/png"`: the 8 bytes `89 50 4E 47 0D 0A 1A 0A`, that is `b"\x89PNG\r\n\x1a\n"`.
- `"image/jpeg"`: the 3 bytes `FF D8 FF`.
- `"image/gif"`: the ASCII text `GIF87a` or `GIF89a`.
- `"image/webp"`: the ASCII text `RIFF`, then any 4 bytes (they hold a size), then `WEBP`.

The signature must start at the first byte and match exactly, case included. For anything else,
including data too short to hold a whole signature, raise `UnsupportedImage`.

Write `image_part(data, max_bytes)`. It returns a new dict that a provider adapter could turn
into any vendor's request format:

```python
{"type": "image", "media_type": "image/png", "data": "iVBORw0KGgo..."}
```

- `"media_type"` is `media_type(data)`, so unsupported data raises `UnsupportedImage`. Check
  the type before the size.
- `"data"` is `data` in standard base64: the alphabet with `+` and `/`, padded with `=`, as one
  `str` with no line breaks.
- The limit applies to that base64 text, because the text is what travels in the request, and
  it is about a third longer than the bytes. If the text is longer than `max_bytes`
  characters, raise `ImageTooLarge(size, max_bytes)`, where `size` is the text's length. Text
  exactly `max_bytes` long is allowed.

Write `estimate_image_tokens(width, height)`. It returns what an image of that many pixels
costs under this illustrative formula:

1. If `width` or `height` is less than 1, raise `ValueError`.
2. If the longer side is over `MAX_EDGE` (1024), scale the image down, keeping its shape. The
   longer side becomes `MAX_EDGE`. The shorter side becomes `shorter * MAX_EDGE / longer`,
   rounded down to a whole pixel, but never below 1. An image within `MAX_EDGE` is never
   scaled up.
3. Cover the image with squares of `PATCH` by `PATCH` pixels (32 by 32). Every started square
   costs one token: the cost is `ceil(width / PATCH) * ceil(height / PATCH)`.

The formula is made up for practice, with round numbers. Providers that count patches or tiles
use the same two ideas, a maximum size beyond which they shrink the image and a cost that grows
with the area, but each has its own numbers, and they change from model to model. Others charge
a fixed budget per image instead.

## Examples

```python
media_type(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")    # "image/png"
media_type(b"\xff\xd8\xff\xe1\x00\x18Exif\x00\x00")   # "image/jpeg"
media_type(b"RIFF\x24\x00\x00\x00WEBPVP8 ")           # "image/webp"
media_type(b"RIFF\x24\x00\x00\x00WAVEfmt ")           # raises UnsupportedImage: a WAV sound
media_type(b"%PDF-1.7\n")                             # raises UnsupportedImage
```

```python
gif = b"GIF89a\x01\x00\x01\x00"
image_part(gif, max_bytes=100)
# {"type": "image", "media_type": "image/gif", "data": "R0lGODlhAQABAA=="}
image_part(gif, max_bytes=16)  # the same: 16 characters is exactly the limit
image_part(gif, max_bytes=15)  # raises ImageTooLarge: size 16, limit 15
image_part(b"%PDF-1.7\n", max_bytes=1)  # raises UnsupportedImage, not ImageTooLarge
```

```python
estimate_image_tokens(100, 50)     # 8: 4 squares across, 2 down
estimate_image_tokens(4000, 3000)  # 768: scaled to 1024 x 768, then 32 x 24 squares
estimate_image_tokens(1920, 1080)  # 576: scaled to 1024 x 576, then 32 x 18 squares
estimate_image_tokens(5000, 3)     # 32: scaled to 1024 x 1, not 1024 x 0
estimate_image_tokens(0, 10)       # raises ValueError
```

## Constraints

- `data` is a `bytes` object of at most 1,000,000 bytes; `max_bytes` is at least 1.
- `width` and `height` are integers below 100,000.

# Images, documents and audio

Most hosted models now read more than text. You can attach a photo, a
scanned form, a PDF or a voice recording to a message and ask about it in
the same request. The request works as described in topic 2, Calling LLM
APIs. What changes is the message's content: a list of parts instead of one
string, each part saying what it holds.

```python
message = {
    "role": "user",
    "content": [
        {"type": "image", "media_type": "image/jpeg", "data": photo_b64},
        {"type": "text", "text": "What is the total on this receipt?"},
    ],
}
```

This shape is provider-neutral; it is the one this topic's exercise
builds. The next page shows how an adapter turns it into each vendor's
format.

## How media becomes tokens

The model still reads tokens, so whatever you attach becomes tokens first:

- **Images.** In most vision-language models, an encoder cuts the image
  into a grid of small squares, called patches, and turns each one, or a
  few neighbours together, into a vector that the language model reads
  alongside the text. This builds on the Vision Transformer, from a 2020
  paper titled "An Image is Worth 16x16 Words". Hosted providers don't
  publish their architectures, but most count image tokens by patches or
  tiles, so resolution drives the cost (page 3).
- **PDFs.** Anthropic, OpenAI and Google describe rendering each page as an
  image and, on most models, also extracting the page's embedded text. The
  model gets both, so it can read a chart and the paragraph about it. A
  scanned PDF has no text layer: the page image is all there is.
- **Audio.** A recording becomes a run of tokens for each slice of time, so
  its cost grows with its length, not its file size.

## Who accepts what

As of December 2026, Anthropic's Claude models take text, images and PDFs
but not audio, so a recording has to be transcribed first. OpenAI's models
take images and files such as PDFs, and audio goes to a model that supports
it or to a transcription endpoint. Google's Gemini models take images,
documents, audio and video. Formats such as Word files are converted to
text or PDF, by you or, for some types, by the provider.

## Media types

Every part declares a media type, also called a MIME type, such as
`image/png` or `application/pdf`. Don't take it from the file name or from
the `Content-Type` a browser sent: either can be wrong, as when an iPhone
HEIC photo is renamed `.jpg`. Read the first bytes instead. Most formats
begin with a fixed signature, their magic bytes:

- **PNG:** the 8 bytes `89 50 4E 47 0D 0A 1A 0A`.
- **JPEG:** `FF D8 FF`.
- **GIF:** the text `GIF87a` or `GIF89a`.
- **WebP:** `RIFF`, four bytes that hold a size, then `WEBP`.
- **PDF:** `%PDF-`.

The WHATWG MIME Sniffing Standard lists the patterns browsers use. In
Python, `mimetypes` guesses only from a name, and `imghdr`, which sniffed
images, was removed in Python 3.13; the exercise has you write the check.

Then compare the type with your provider's list. As of December 2026, PNG,
JPEG and WebP work at all three providers. GIF works at Anthropic, which
reads only the first frame of an animation, and at OpenAI if it isn't
animated. Gemini's image guide adds HEIC and HEIF, and its API reference
also names GIF and AVIF. Convert anything outside your provider's list,
such as TIFF, to PNG or JPEG before you send it.

Sources: [An Image is Worth 16x16 Words](https://arxiv.org/abs/2010.11929),
[Anthropic vision](https://platform.claude.com/docs/en/build-with-claude/vision),
[Anthropic PDFs](https://platform.claude.com/docs/en/build-with-claude/pdf-support),
[OpenAI images](https://developers.openai.com/api/docs/guides/images-vision),
[OpenAI files](https://developers.openai.com/api/docs/guides/file-inputs),
[Gemini documents](https://aistudio.google.com/docs/document-processing?generate-content=true),
[Gemini images](https://aistudio.google.com/docs/image-understanding?generate-content=true),
[Gemini API reference](https://aistudio.google.com/api-reference/generate-content),
[WHATWG MIME Sniffing](https://mimesniff.spec.whatwg.org/).

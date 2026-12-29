# Inline, by URL or uploaded

There are three ways to get a file to a model, and the big APIs offer all
three. They differ in request size, reuse, and where your data ends up.

## Inline, as base64

The bytes go inside the JSON body as base64 text. There is nothing else to
manage. The cost is size: base64 turns every 3 bytes into 4 characters, so a
6 MB photo becomes 8 MB of text, and some providers state their limits on
that encoded size. With a classic stateless chat API, an image sent in the
first turn travels again with every later turn, which Anthropic's docs warn
makes requests bigger and slower as a conversation grows. Server-side state
(topic 2, Calling LLM APIs) avoids the resend, but the model still reads the
image on every turn.

## By URL

You send a link, and the provider downloads the file itself. The request
stays small, but the file has to be reachable from the provider's servers:
public, or behind a pre-signed URL that grants access for a limited time.
The download can fail, the file can change between two requests that look
the same, and the link lands in the logs of the provider and the file's
host. Gemini's docs say a URL is fetched on each request, and Anthropic
lets an organisation's admin turn URL sources off.

## Uploaded once, used by ID

A Files API stores the file and returns an ID for later requests to point
to. Upload a long PDF once and ask ten questions without sending it ten
times. The ID saves bandwidth, not tokens: the file is billed as input on
every request that uses it. As of December 2026, lifetimes differ: Gemini
deletes uploads after 48 hours, while Anthropic and OpenAI keep them until
you delete them or an expiry you chose passes. Stored files are data you
now have to look after (page 5).

A sound default: inline for small files used once; upload for large files
and anything used across several turns; a URL for a file that already
lives at a stable public or pre-signed address.

## One part, three shapes

An adapter maps the neutral part from page 1 to each vendor's format. For
an inline image, as of December 2026:

```python
def to_anthropic(part):
    return {"type": "image", "source": {
        "type": "base64", "media_type": part["media_type"],
        "data": part["data"]}}


def to_openai_chat(part):
    url = f"data:{part['media_type']};base64,{part['data']}"
    return {"type": "image_url", "image_url": {"url": url}}


def to_gemini(part):
    return {"inlineData": {"mimeType": part["media_type"],
                           "data": part["data"]}}
```

The OpenAI shape is for Chat Completions, which takes a link or a `data:`
URL, the form web pages use to embed images. OpenAI's Responses API uses an
`input_image` part, with `image_url` as a plain string or a `file_id`. For
links and uploads, Anthropic's `source` type becomes `url` or `file`, and
Gemini takes a `fileData` part with a `fileUri`.

## Limits

Check sizes before you send, because an oversized request fails only after
the upload. Some examples as of December 2026, which change often:

- **Anthropic:** 10 MB per image, measured base64-encoded, and at most
  8,000 by 8,000 pixels; 128 MB per request; uploads up to 500 MB.
- **OpenAI:** up to 1,500 images and 512 MB per request; files such as
  PDFs under 50 MB each and 50 MB in total per request.
- **Gemini:** inline data up to 100 MB per request (50 MB for PDFs) by
  its input guide, though its image guide still says 20 MB; files behind
  URLs up to 15 MB each; uploads up to 2 GB.

Pages, pixels and image counts have limits too, and the context window can
fill before any of them.

Sources: [Anthropic vision](https://platform.claude.com/docs/en/build-with-claude/vision),
[Anthropic Files API](https://platform.claude.com/docs/en/build-with-claude/files),
[OpenAI images](https://developers.openai.com/api/docs/guides/images-vision),
[OpenAI files](https://developers.openai.com/api/docs/guides/file-inputs),
[Gemini input methods](https://aistudio.google.com/docs/file-input-methods?generate-content=true),
[Gemini images](https://aistudio.google.com/docs/image-understanding?generate-content=true),
[MDN on data URLs](https://developer.mozilla.org/en-US/docs/Web/URI/Reference/Schemes/data).

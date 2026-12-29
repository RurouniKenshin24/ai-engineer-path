# Keeping uploads private

Photos and documents carry more personal data than most prompts: faces,
names and addresses, card and account numbers, medical letters, other
people's messages in a screenshot. Sending one to a model API gives a copy
to another company, so decide what leaves, what is kept and for how long.

## Send less

- **Strip metadata.** Phone photos usually carry Exif data: the device,
  the time and, when location tagging is on, GPS coordinates. Anthropic
  and OpenAI say their models don't read it, but it still travels in the
  file's bytes and is stored with any upload. Re-encoding the image, as
  you do when you downscale, can drop it; check, because some tools copy
  it across.
- **Crop and redact on your side.** Send only the region the task needs,
  and blank out card numbers, faces and other people's details first.
- **Send text when text will do.** Local OCR or a PDF library keeps the
  document on your machine and sends only the words you choose.

## Know what is kept

Policies differ by provider, tier and contract, and they change, so read
your provider's data terms. As of December 2026:

- **Training.** OpenAI says data sent to its API isn't used for training
  unless you opt in, and Anthropic says it doesn't train on uploaded
  images. Google's terms say content sent to the unpaid Gemini API tier is
  used to improve its products and may be read by human reviewers, and ask
  you not to send sensitive or personal information there; the paid tier
  doesn't use your prompts that way.
- **Logs.** Providers keep requests for a while to detect abuse, for
  example up to 30 days by default at OpenAI. Some offer zero data
  retention to eligible customers, for eligible features only.
- **Stored files.** Uploads stay until they are deleted or expire. Gemini
  deletes them after 48 hours. Anthropic and OpenAI keep them until you
  delete them or an expiry you set passes, and neither one's Files API is
  eligible for zero data retention. If you depend on zero retention, send
  files inline, which it can cover.

## Design for it

- **Delete uploads** when the task is done, or set an expiry when you
  upload.
- **Never take a file ID from a user.** At Anthropic, any key with access
  to a workspace can use every file uploaded to it, so a user who sends
  another user's file ID could read that file. Keep the link between users
  and their files in your own app, and give each tenant its own workspace.
- **Keep URLs private and short-lived.** Hand the provider a pre-signed URL
  that expires in minutes, not a link to a public bucket.
- **Tell people.** Say in your product what is sent where, get consent
  before you send other people's data, and check whether your users'
  data has to stay in a region.
- **Keep base64 out of your logs.** A logged request holds the whole file,
  personal data and all. Log the media type and size instead:

```python
def loggable(content):
    """A copy of message content that is safe to write to logs."""
    safe = []
    for part in content:
        if "data" in part:
            size = len(part["data"])
            part = {**part, "data": f"<{size:,} base64 characters>"}
        safe.append(part)
    return safe
```


Sources: [Anthropic Files API](https://platform.claude.com/docs/en/build-with-claude/files),
[Anthropic vision FAQ](https://platform.claude.com/docs/en/build-with-claude/vision#faq),
[OpenAI data controls](https://developers.openai.com/api/docs/guides/your-data),
[Gemini API terms](https://aistudio.google.com/docs/terms),
[Gemini Files API](https://aistudio.google.com/docs/files?generate-content=true),
[ExifTool GPS tags](https://exiftool.org/TagNames/GPS.html).

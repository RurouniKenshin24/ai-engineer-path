# Timeouts, keys and testing

## Timeouts and repeated work

Give every call a timeout. Use a short one for connecting, since a server
you can't reach in a few seconds is better tried again, and size the read
timeout to the work. A reply of 2,000 tokens at 50 tokens a second takes
about 40 seconds, and a non-streamed request sends nothing until the end, so
a 30-second read timeout fails every time. With streaming, the read timeout
only has to cover the longest quiet gap. SDK defaults are generous: as of
December 2026, OpenAI's and Anthropic's Python SDKs wait up to 10 minutes
and retry a timeout twice. For a person who is waiting, add one deadline for
the whole operation, retries included.

A timeout means that you stopped waiting, not that the server stopped
working. The request may have finished, and been billed; OpenAI's error
guide warns that after a lost connection the server may already have
accepted the request. A plain generation call changes nothing except your
bill, so it is safe to retry. Calls that create something, such as an
uploaded file, a batch job or a turn added to a stored conversation, can
end up done twice. So can the actions your code takes on a reply, like
sending an email or issuing a refund. Make them idempotent: give each
operation an ID, record it when the operation completes, and check that
record before acting. Where an API accepts an idempotency key, send the
same key with every retry of one operation.

## Keeping keys safe

Anthropic, OpenAI and Google give much the same advice:

- **Keep keys out of source control, client code and prompts.** A browser
  or mobile app calls your backend, and only the backend holds the key.
- **Load them at run time** from the environment or a secrets manager. The
  official SDKs read a standard variable, such as `OPENAI_API_KEY`,
  `ANTHROPIC_API_KEY` or `GEMINI_API_KEY`.
- **Contain a leak.** Use separate keys for each person, app and
  environment, each with the narrowest scope and spend limit on offer, so
  that you can revoke one without stopping everything.
- **Keep them out of logs.** Never log request headers, and redact keys
  from error reports.
- **Rotate them,** and revoke one at once if it may have leaked. GitHub's
  secret scanning recognises several providers' key formats, which helps,
  but it is a safety net rather than a plan.

## Testing with fakes

Real calls make poor unit tests: they cost money, need a key, run slowly and
vary from run to run (topic 1, LLM fundamentals), and you can't make them
fail on demand with a 529 or a stream cut in half, which are the cases you
most need to test. So put the HTTP call behind one small function, and pass
it in. In tests, pass a fake that returns scripted responses, errors and
events, and a fake `sleep` that records waits, so that five retries take no
time.

```python
class FakeTransport:
    """Stands in for the HTTP call: returns or raises, in order."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.requests = []

    def __call__(self, body):
        self.requests.append(body)  # so tests can check what was sent
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome
```

Save a few real responses and streams as fixtures, with keys removed, so
that your fakes match what providers actually send. Keep a handful of live
tests that you run on purpose rather than on every commit, to catch an API
change. Whether the model's answers are any good is a separate question,
answered by evals in topic 14, Evals and LLMOps.

Sources: [OpenAI error codes](https://developers.openai.com/api/docs/guides/error-codes),
[Anthropic Python SDK](https://platform.claude.com/docs/en/cli-sdks-libraries/sdks/python),
[Anthropic API keys](https://platform.claude.com/docs/en/manage-claude/api-keys),
[OpenAI key safety](https://help.openai.com/en/articles/5112595-best-practices-for-api-key-safety),
[Gemini API keys](https://aistudio.google.com/docs/api-key).

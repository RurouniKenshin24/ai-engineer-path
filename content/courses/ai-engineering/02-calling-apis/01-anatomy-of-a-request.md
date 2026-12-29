# Anatomy of a request

Underneath every vendor's SDK, a call to a hosted model is plain HTTP: your
code sends a POST with a JSON body and credentials, usually an API key in a
header, and gets JSON back, or a stream of events (page 3). An SDK adds
typed objects, retries and helpers, but you still need to know the raw
shape. It is what you read in logs and error messages, and what you
translate when you add a second provider.

## What a request holds

- **The model:** its ID, ideally a pinned version (topic 1, LLM
  fundamentals).
- **Instructions:** the system prompt, which sets the role, the rules and
  the output format for the whole conversation.
- **Messages:** the conversation so far, oldest first, each with a role.
  `user` messages come from the person or your app. `assistant` messages
  are the model's earlier replies, sent back so that it can see them. Tool
  calls and their results travel as messages too (topic 4, Structured
  output and tool use).
- **An output limit:** the most tokens the reply may use. Some APIs
  require it.
- **Options:** streaming, stop sequences, tool definitions, reasoning
  effort, and on many APIs a JSON schema that the reply must follow, which
  topic 4 covers.

## One request, three shapes

The ideas match from one provider to the next; the field names do not.
Here `turns` is a list such as `[{"role": "user", "content": "Hi"}]`, and
the shapes are as of December 2026:

```python
def chat_completions(model, system, turns, max_out):
    """OpenAI Chat Completions: the instructions are a message."""
    return {
        "model": model,
        "messages": [{"role": "system", "content": system}, *turns],
        "max_completion_tokens": max_out,
    }


def anthropic_messages(model, system, turns, max_out):
    """Anthropic Messages: a top-level system field."""
    return {
        "model": model,
        "system": system,
        "messages": turns,
        "max_tokens": max_out,  # required
    }


def gemini_generate_content(system, turns, max_out):
    """Gemini generateContent: the model goes in the URL path."""
    return {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [
            {
                "role": "model" if t["role"] == "assistant" else "user",
                "parts": [{"text": t["content"]}],
            }
            for t in turns
        ],
        "generationConfig": {"maxOutputTokens": max_out},
    }
```

An adapter has to absorb exactly these differences: where the instructions
go, what the model's own role is called, whether text is a string or a
list of parts, and what the output limit is named. There are more. OpenAI
also accepts a `developer` role, which takes the place of `system` on its
reasoning models, and its newer Responses API takes `instructions` and
`input` instead of `messages`. The key goes in a header:
`Authorization: Bearer` for OpenAI and for Anthropic, which still accepts
its older `x-api-key`, and `x-goog-api-key` for Gemini.

## One shape, many providers

So much code was written against OpenAI's Chat Completions that many other
services accept the same shape at their own base URL, among them Google's
Gemini API, Anthropic's API and local servers such as Ollama. Change the
base URL, the key and the model name, and one client talks to all of them.
A gateway goes a step further: a service such as OpenRouter or Cloudflare
AI Gateway sits between your app and many providers, and adds features
such as logs and cost tracking, caching, rate limits and fallback to
another model.

The price is the lowest common denominator. A compatibility layer carries
only the features both sides share. As of December 2026, Anthropic's has no
prompt caching and is meant mainly for testing and comparing models, and
Google's is in beta, with advice to call its native API unless you already
use OpenAI's libraries. A gateway is also one more company that sees your
prompts and holds your keys. Use compatibility to compare models quickly,
and the native API, or a thin adapter of your own, where a provider's
feature matters to you.

API references: [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create),
[OpenAI Responses](https://developers.openai.com/api/reference/resources/responses/methods/create),
[Anthropic Messages](https://platform.claude.com/docs/en/api/messages/create),
[Gemini generateContent](https://aistudio.google.com/api-reference/generate-content).
Compatibility: [Anthropic](https://platform.claude.com/docs/en/cli-sdks-libraries/libraries/openai-sdk),
[Gemini](https://aistudio.google.com/docs/openai),
[Ollama](https://docs.ollama.com/api/openai-compatibility).
Gateways: [OpenRouter](https://openrouter.ai/docs/quickstart),
[Cloudflare AI Gateway](https://developers.cloudflare.com/ai-gateway/).

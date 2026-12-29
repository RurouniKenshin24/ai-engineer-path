"""Ask a model for JSON and validate it against a pydantic model.

The instruction to answer with JSON, with the schema, is added to the system prompt, so
the request's messages stay as the caller wrote them. A reply that doesn't validate is
sent back once with the error.
"""

import json
import re
from dataclasses import replace

from pydantic import BaseModel

from aep.ai.base import AIError, AIRequest, Message, Provider, complete
from aep.ai.redact import redact

# A brace that can open a JSON object; one in prose, as in "{name}", can't.
_OBJECT_START = re.compile(r'\{(?=\s*["}])')
_MAX_ERROR_CHARS = 1000
# A cut-off reply stopped at the model's output limit or at its context window. Either way a
# shorter input or a model with larger limits helps; asking again as it is wouldn't.
CUT_OFF_HINT = (
    "The reply reached the model's length or context limit. Try a shorter input, or choose a"
    " model with larger limits with `practice setup`."
)


def complete_json[M: BaseModel](provider: Provider, req: AIRequest, schema: type[M]) -> M:
    """The model's reply as a schema instance.

    AIError if two replies don't validate, or a reply was cut off at the token limit. The
    provider is called directly, so a caller with attachments runs apply_fallbacks first.
    """
    instruction = (
        "Answer with one JSON object only, no other text, matching this JSON schema:\n"
        + json.dumps(schema.model_json_schema())
    )
    req = replace(req, system=f"{req.system}\n\n{instruction}")
    reply = _reply(provider, req)
    try:
        return _parse(reply, schema)
    except ValueError as error:  # covers JSONDecodeError and pydantic's ValidationError
        problem = redact(str(error))[:_MAX_ERROR_CHARS]

    retry = (
        *req.messages,
        Message("assistant", reply or "(no text)"),  # providers refuse an empty message
        Message("user", f"That answer isn't valid:\n{problem}\nSend only the JSON object."),
    )
    reply = _reply(provider, replace(req, messages=retry))
    try:
        return _parse(reply, schema)
    except ValueError as error:
        raise AIError("The model didn't return valid data.") from error


def _reply(provider: Provider, req: AIRequest) -> str:
    """The reply's text. A cut-off one is refused at once: asking again would be cut too."""
    response = complete(provider, req)
    if response.truncated:
        raise AIError(
            "The reply was cut off before the data was complete.",
            hint=CUT_OFF_HINT,
        )
    return response.text


def _parse[M: BaseModel](reply: str, schema: type[M]) -> M:
    """The first JSON object in the reply, fenced or not, validated."""
    start = _OBJECT_START.search(reply)
    if start is None:
        raise ValueError("The answer holds no JSON object.")
    data, _ = json.JSONDecoder().raw_decode(reply, start.start())
    return schema.model_validate(data)

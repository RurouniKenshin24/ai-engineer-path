"""Reading a resume into evidence and a job post into requirements.

The faithfulness guard is here: a claim about the candidate is kept only if the words it
quotes are in their resume. Neither request has web search on.
"""

import re
import unicodedata
from functools import cache
from importlib.resources import files

from aep.ai.base import AIRequest, Message, Provider
from aep.ai.structured import complete_json
from aep.errors import AEPError
from aep.prep.ingest import SourceText
from aep.prep.models import JobInfo, Profile

PREP_MAX_TOKENS = 8_000  # thinking included; only the tokens used are billed
_PLAIN_PUNCTUATION = str.maketrans(
    dict.fromkeys("‐‑‒–—―−", "-")
    | dict.fromkeys("‘’‚‛", "'")
    | dict.fromkeys("“”„‟", '"')
    | dict.fromkeys("*_`")  # Markdown emphasis: a .md resume is read raw
)


def quote_found(quote: str, source: str) -> bool:
    """Whether source contains quote as whole words, however each is spaced, cased,
    punctuated or emphasised."""
    quote = _normalise(quote)
    if not quote:
        return False
    # "Rust" isn't in "trust". An end that is punctuation, as in "(AWS)", may touch a word.
    # A "+" or "#" after a word is part of it: "C" isn't in "C++" or "C#".
    before = r"(?<!\w)" if quote[0].isalnum() else ""
    after = r"(?![\w+#])" if quote[-1].isalnum() else ""
    return re.search(before + re.escape(quote) + after, _normalise(source)) is not None


def extract_profile(resume: SourceText, provider: Provider) -> tuple[Profile, list[str]]:
    """The resume's evidence, and a warning for each claim the guard dropped."""
    found = complete_json(provider, _request("profile", "RESUME", resume), Profile)
    kept, warnings = [], []
    for item in found.evidence:
        if item.text.strip() and quote_found(item.source_quote, resume.text):
            kept.append(item.model_copy(update={"id": f"E{len(kept) + 1}"}))
        else:
            quote = " ".join(item.source_quote.split())
            shown = " ".join(item.text.split()) or (f'"{quote}"' if quote else "(no text)")
            warnings.append(f"Ignored a claim not found in your resume: {shown}")
    if not kept:
        raise AEPError(
            "None of what the model found could be matched to your resume's text.",
            hint="Check the resume file, or try another model.",
        )
    return Profile(evidence=kept), warnings


def extract_job(job: SourceText, provider: Provider) -> JobInfo:
    """The job post's company, role and requirements. A blank requirement is dropped."""
    found = complete_json(provider, _request("job", "JOB POST", job), JobInfo)
    requirements = [r for r in found.requirements if r.text.strip()]
    if not requirements:
        raise AEPError(
            "Couldn't find any requirements in the job post.",
            hint="Check the job text, or paste it instead.",
        )
    numbered = [r.model_copy(update={"id": f"R{n}"}) for n, r in enumerate(requirements, 1)]
    return found.model_copy(update={"requirements": numbered})


@cache
def load_prompt(name: str) -> str:
    """A prep prompt's text, from aep/prep/prompts, shipped inside the package."""
    return (files("aep.prep") / "prompts" / f"{name}.md").read_text(encoding="utf-8").strip()


def _request(prompt: str, label: str, source: SourceText) -> AIRequest:
    """The named prompt as the system prompt, and the source's text under its label."""
    return AIRequest(
        system=load_prompt(prompt),
        messages=(Message("user", f"{label}\n{source.text}"),),
        max_tokens=PREP_MAX_TOKENS,
    )


def _normalise(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold().translate(_PLAIN_PUNCTUATION)
    return " ".join(text.split())

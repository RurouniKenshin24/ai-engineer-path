"""Researching the company behind a job post on the web.

This is the only prep request with web search on, so it holds only what the job
post says about the job: the company, the role, the location and the requirements. Never
anything from the resume: a search engine sees the queries the model makes from it.
"""

from dataclasses import dataclass
from string import Template

from aep.ai.base import AIRequest, Citation, Message, Provider, complete
from aep.ai.capabilities import PAGE_READ_LIMIT, WEB_SEARCH_LIMIT
from aep.ai.fallbacks import apply_fallbacks
from aep.config import RUNTIME_LABELS
from aep.prep.extract import PREP_MAX_TOKENS, load_prompt
from aep.prep.models import JobInfo

CUT_OFF = "(Cut off at the length limit.)"  # ends a reply that came back truncated
RESEARCH_OFF = "Research was turned off."
NO_COMPANY = "The job post names no company, so there was nothing to research."


@dataclass(frozen=True)
class Research:
    summary_md: str  # the model's Markdown; "" when nothing was asked
    citations: tuple[Citation, ...]
    searched: bool  # the request went out with web search on, after the fallbacks
    note: str = ""  # when not searched, why, as a sentence for sources.md
    notes: tuple[str, ...] = ()  # the provider's notes on the reply, as one still searching


def research_company(job: JobInfo, provider: Provider) -> Research:
    """The company's products, recent news and reported interview process, with sources.

    When the provider can't search the web, the model answers from what it knows, and the
    note says why there was no search. A reply cut off at the length limit keeps its text
    and ends with CUT_OFF. The provider's notes on the reply, as Claude's when it was still
    searching after its last continuation, are kept in notes.
    """
    req = AIRequest(
        system=research_prompt(),
        messages=(Message("user", _about(job)),),
        web_search=True,
        max_tokens=PREP_MAX_TOKENS,
    )
    label = RUNTIME_LABELS.get(provider.name, provider.name)
    req, notes = apply_fallbacks(req, provider.capabilities(), label=label)
    response = complete(provider, req)
    summary = response.text.strip()
    if response.truncated:
        summary = f"{summary}\n\n{CUT_OFF}".strip()
    return Research(
        summary,
        response.citations,
        searched=req.web_search,
        note=" ".join(notes),
        notes=response.notes,
    )


def research_prompt() -> str:
    """The research prompt, with the web budget a request has (aep.ai.capabilities) filled
    in: the Claude adapter's caps, which the other providers' models are asked to keep to."""
    return Template(load_prompt("research")).substitute(
        searches=_counted(WEB_SEARCH_LIMIT, "web search", "web searches"),
        page_reads=_counted(PAGE_READ_LIMIT, "page", "pages"),
    )


def _counted(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"


def _about(job: JobInfo) -> str:
    """What the job post says about the job, in labelled parts."""
    parts = [("COMPANY", job.company), ("ROLE", job.role)]
    if job.location:
        parts.append(("LOCATION", job.location))
    parts.append(("REQUIREMENTS", "\n".join(f"- {r.text}" for r in job.requirements)))
    return "\n\n".join(f"{label}\n{text}" for label, text in parts)

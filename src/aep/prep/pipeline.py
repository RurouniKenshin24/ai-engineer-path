"""The prep pipeline, with no UI: a resume and a job post in, everything the documents need out.

`practice prep` (services.run_prep) wraps it with the questions, consent, progress and
writing; the prep eval suite runs it as it is.
"""

from collections.abc import Callable
from dataclasses import dataclass

from aep.ai.base import Provider
from aep.content import ContentBundle
from aep.prep.extract import extract_job, extract_profile
from aep.prep.generate import (
    DraftKind,
    GapAnalysis,
    StudyItem,
    analyse_gaps,
    draft_text,
    plan_study,
)
from aep.prep.ingest import MAX_SOURCE_CHARS, SourceText
from aep.prep.models import JobInfo, Profile
from aep.prep.render import link_hosts
from aep.prep.research import CUT_OFF, NO_COMPANY, RESEARCH_OFF, Research, research_company
from aep.progress import Stats

# Each draft: the step shown while it is written, and its name in a warning.
_DRAFTS: dict[DraftKind, tuple[str, str]] = {
    "questions": ("Drafting likely interview questions…", "The likely questions (03)"),
    "stories": ("Drafting interview stories…", "The story drafts (04)"),
    "resume": ("Drafting resume suggestions…", "The resume suggestions (05)"),
}


@dataclass(frozen=True)
class PrepResult:
    profile: Profile
    job: JobInfo
    research: Research
    gaps: GapAnalysis
    study: list[StudyItem]
    questions_md: str
    stories_md: str
    resume_md: str
    warnings: list[str]  # extraction's, and any input or reply that was cut short
    # The job page's host and those of the URLs in the resume and the job post: links to them
    # stay links in the documents (render.clean).
    source_hosts: frozenset[str] = frozenset()


def run_pipeline(
    resume: SourceText,
    job: SourceText,
    provider: Provider,
    *,
    stats: Stats,
    content: ContentBundle,
    web: bool = True,
    on_step: Callable[[str], None] = lambda _: None,
) -> PrepResult:
    """Extract, research, analyse, plan and draft, calling on_step before each step.

    web=False skips the research request (the eval's smoke runs), as a job post that names no
    company does. An error stops it, with nothing kept.
    """
    warnings = [
        f"Only the first {MAX_SOURCE_CHARS:,} characters of {name} were read."
        for name, source in (("your resume", resume), ("the job post", job))
        if source.cut
    ]
    on_step("Finding what your resume shows…")
    profile, dropped = extract_profile(resume, provider)
    warnings += dropped
    on_step("Listing the job's requirements…")
    job_info = extract_job(job, provider)

    if not web:
        research = Research("", (), searched=False, note=RESEARCH_OFF)
    elif not job_info.company.strip():
        research = Research("", (), searched=False, note=NO_COMPANY)
    else:
        on_step(f"Researching {job_info.company}…")
        research = research_company(job_info, provider)
        if not research.summary_md:
            warnings.append("The company research (sources.md) came back empty.")
        elif research.summary_md.endswith(CUT_OFF):
            warnings.append("The company research (sources.md) was cut off at the length limit.")
        warnings += [f"The company research (sources.md): {note}" for note in research.notes]

    on_step("Matching your resume to each requirement…")
    gaps = analyse_gaps(profile, job_info, provider)
    on_step("Planning what to practise…")
    study = plan_study(gaps, job_info, stats, content, provider)

    drafts: dict[DraftKind, str] = {}
    for kind, (step, name) in _DRAFTS.items():
        on_step(step)
        drafts[kind] = draft_text(
            kind, profile=profile, job=job_info, research=research, gaps=gaps, provider=provider
        )
        if not drafts[kind]:
            warnings.append(f"{name} came back empty.")
        elif drafts[kind].endswith(CUT_OFF):
            warnings.append(f"{name} were cut off at the length limit.")

    return PrepResult(
        profile=profile,
        job=job_info,
        research=research,
        gaps=gaps,
        study=study,
        questions_md=drafts["questions"],
        stories_md=drafts["stories"],
        resume_md=drafts["resume"],
        warnings=warnings,
        source_hosts=link_hosts(resume.text, job.text, job.origin),
    )

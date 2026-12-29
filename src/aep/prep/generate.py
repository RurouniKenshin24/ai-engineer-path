"""What the model writes for prep: the gap analysis, the study plan and the drafts.

Each check here is deterministic and reads ids, not meaning: the evidence ids a match cites must be
the resume's, a draft line citing one that isn't is flagged, every requirement gets a status, and a
study item must name something the app has. A reply can still say more than its evidence's quotes
do. The model sees each evidence item as the resume's own words (Evidence.source_quote) with its
own label beside it, and the drafts see the gap analysis's notes; the prompts tell it to judge from
the quotes alone. None of these requests has web search on, and only the questions see the company
research.
"""

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel

from aep.ai.base import AIRequest, Message, Provider, complete
from aep.ai.structured import complete_json
from aep.content import ContentBundle
from aep.prep.extract import PREP_MAX_TOKENS, load_prompt
from aep.prep.models import JobInfo, Profile
from aep.prep.research import CUT_OFF, Research
from aep.progress import Stats

NOT_ASSESSED = "Not assessed — check this yourself."
NO_EVIDENCE = "No evidence from your resume."
UNKNOWN_EVIDENCE = " ⚠ check: cites evidence that isn't in your resume"
DraftKind = Literal["questions", "stories", "resume"]
_DRAFT_PROMPTS: dict[DraftKind, str] = {
    "questions": "questions",
    "stories": "stories",
    "resume": "suggestions",
}
# What a draft cites evidence in: anything in square brackets or in parentheses on one line,
# as [E3], [E3, R2], (E3) or [E2-E5].
_CITATION_GROUP = re.compile(r"\[[^\[\]\n]*\]|\([^()\n]*\)")
_EVIDENCE_RANGE = re.compile(r"\bE(\d+)\s*[-–—]\s*E?(\d+)\b", re.IGNORECASE)
_EVIDENCE_ID = re.compile(r"\bE\d+\b", re.IGNORECASE)


class Match(BaseModel):
    requirement_id: str
    evidence_ids: list[str]
    status: Literal["met", "partial", "gap"]
    note: str


class GapAnalysis(BaseModel):
    matches: list[Match]


class StudyItem(BaseModel):
    ref: str  # an exercise id, a recall track, a resource id, or a course topic's id
    reason: str


class _StudyPlan(BaseModel):
    items: list[StudyItem]


def analyse_gaps(profile: Profile, job: JobInfo, provider: Provider) -> GapAnalysis:
    """One match per requirement, in the post's order.

    Evidence ids that aren't the resume's are removed; a "met" or "partial" left with none
    becomes a gap. A requirement the model skipped is a gap, "Not assessed"; one it named
    twice keeps its first match, and one it made up is dropped.
    """
    parts = [("REQUIREMENTS", _requirements(job)), ("EVIDENCE", _evidence(profile))]
    found = complete_json(provider, _request("gaps", parts), GapAnalysis)
    known = {item.id for item in profile.evidence}
    wanted = {requirement.id for requirement in job.requirements}
    matches: dict[str, Match] = {}
    for found_match in found.matches:
        requirement_id = found_match.requirement_id.strip().upper()
        if requirement_id in wanted and requirement_id not in matches:
            matches[requirement_id] = _supported(found_match, requirement_id, known)
    return GapAnalysis(
        matches=[
            matches.get(r.id)
            or Match(requirement_id=r.id, evidence_ids=[], status="gap", note=NOT_ASSESSED)
            for r in job.requirements
        ]
    )


def plan_study(
    gaps: GapAnalysis, job: JobInfo, stats: Stats, content: ContentBundle, provider: Provider
) -> list[StudyItem]:
    """What to practise, picked by the model from a catalogue of the app's exercises, recall
    tracks, resources and course topics. A ref that isn't in it is dropped, and so is a
    repeat."""
    parts = [
        ("REQUIREMENTS", _requirements(job, gaps)),
        ("PRACTICE RECORD", _record(stats)),
        ("CATALOGUE", _catalogue(content)),
    ]
    found = complete_json(provider, _request("study", parts), _StudyPlan)
    refs = {*content.exercises, *recall_tracks(content), *content.resources, *content.topics}
    picked: dict[str, StudyItem] = {}
    for item in found.items:
        ref = item.ref.strip()
        if ref in refs and ref not in picked:
            picked[ref] = item.model_copy(update={"ref": ref})
    return list(picked.values())


def draft_text(
    kind: DraftKind,
    *,
    profile: Profile,
    job: JobInfo,
    research: Research,
    gaps: GapAnalysis,
    provider: Provider,
) -> str:
    """The model's Markdown for the likely questions, story drafts or resume suggestions.

    Questions draw on the research and see no evidence; stories and suggestions see the
    evidence and not the research. In those two, a line that cites an id the resume doesn't
    have ends with UNKNOWN_EVIDENCE. A reply cut off at the length limit keeps its text and
    ends with CUT_OFF; an empty one is "".
    """
    parts = [("JOB", _job(job)), ("REQUIREMENTS", _requirements(job))]
    if kind != "questions":
        parts.append(("EVIDENCE", _evidence(profile)))
    parts.append(("GAP ANALYSIS", _gap_lines(gaps)))
    if kind == "questions":
        parts.append(("RESEARCH", research.summary_md.strip() or "(none)"))
    system = f"{load_prompt('drafts')}\n\n{load_prompt(_DRAFT_PROMPTS[kind])}"
    request = AIRequest(
        system=system, messages=(Message("user", _labelled(parts)),), max_tokens=PREP_MAX_TOKENS
    )
    response = complete(provider, request)
    text = re.sub(r"\A\s*\n", "", response.text).rstrip()  # the first line keeps its indent
    if kind != "questions":
        text = _flag_unknown_evidence(text, {item.id for item in profile.evidence})
    if response.truncated:
        text = f"{text}\n\n{CUT_OFF}" if text else CUT_OFF  # the first line keeps its indent
    return text


def recall_tracks(content: ContentBundle) -> dict[str, int]:
    """The recall tracks that have questions outside the courses, each with how many of those,
    in the content's order. `practice recall --track` doesn't count on course questions."""
    tracks: dict[str, int] = {}
    for question in content.recall.values():
        if not question.course:
            tracks[question.track] = tracks.get(question.track, 0) + 1
    return tracks


def _supported(found: Match, requirement_id: str, known: set[str]) -> Match:
    """The match with only the resume's evidence ids, each once; a gap if none is left."""
    ids = list(dict.fromkeys(i.strip().upper() for i in found.evidence_ids))
    ids = [i for i in ids if i in known]
    update: dict[str, object] = {"requirement_id": requirement_id, "evidence_ids": ids}
    if found.status != "gap" and not ids:
        update |= {"status": "gap", "note": f"{NO_EVIDENCE} {found.note.strip()}".strip()}
    return found.model_copy(update=update)


def _flag_unknown_evidence(text: str, known: set[str]) -> str:
    """The text with UNKNOWN_EVIDENCE at the end of each line that cites an id not in known.

    An id counts wherever it is in square brackets or parentheses, beside other ids or not;
    a range, as [E2-E9], is checked at both ends.
    """
    lines = text.split("\n")
    for index, line in enumerate(lines):
        if _cited(line) - known:
            lines[index] = line.rstrip() + UNKNOWN_EVIDENCE
    return "\n".join(lines)


def _cited(line: str) -> set[str]:
    """The evidence ids the line cites, upper-cased."""
    cited: set[str] = set()
    for group in _CITATION_GROUP.finditer(line):
        cited |= {f"E{n}" for ends in _EVIDENCE_RANGE.findall(group[0]) for n in ends}
        cited |= {found.upper() for found in _EVIDENCE_ID.findall(group[0])}
    return cited


def _request(prompt: str, parts: Sequence[tuple[str, str]]) -> AIRequest:
    return AIRequest(
        system=load_prompt(prompt),
        messages=(Message("user", _labelled(parts)),),
        max_tokens=PREP_MAX_TOKENS,
    )


def _labelled(parts: Sequence[tuple[str, str]]) -> str:
    """Each part under its label, as the prompts describe them."""
    return "\n\n".join(f"{label}\n{text}" for label, text in parts)


def _job(job: JobInfo) -> str:
    lines = [f"Company: {job.company or '(not named)'}", f"Role: {job.role}"]
    if job.location:
        lines.append(f"Location: {job.location}")
    if job.work_model:
        lines.append(f"Work model: {job.work_model}")
    return "\n".join(lines)


def _requirements(job: JobInfo, gaps: GapAnalysis | None = None) -> str:
    """A line per requirement: "R1 (must) …", or with gaps, "R1 (must, met) …: note"."""
    if gaps is None:
        return "\n".join(f"{r.id} ({r.kind}) {r.text}" for r in job.requirements)
    by_id = {match.requirement_id: match for match in gaps.matches}
    lines = []
    for r in job.requirements:
        found = by_id.get(r.id)
        status, note = (found.status, found.note) if found else ("gap", NOT_ASSESSED)
        lines.append(f"{r.id} ({r.kind}, {status}) {r.text}: {note}")
    return "\n".join(lines)


def _evidence(profile: Profile) -> str:
    """A line per evidence item: its id, kind and quote, with the model's text as a label."""
    return "\n".join(
        f'[{item.id}] ({item.kind}) quote: "{item.source_quote}" (label: {item.text})'
        for item in profile.evidence
    )


def _gap_lines(gaps: GapAnalysis) -> str:
    lines = []
    for match in gaps.matches:
        evidence = f"; evidence: {', '.join(match.evidence_ids)}" if match.evidence_ids else ""
        lines.append(f"{match.requirement_id} {match.status}{evidence}; note: {match.note}")
    return "\n".join(lines)


def _record(stats: Stats) -> str:
    """What the learner has practised, from `practice stats`."""
    if not (stats.without_ai or stats.with_help or stats.recall_answered):
        return "Nothing practised yet."
    lines = [f"Exercises solved: {stats.without_ai} without AI, {stats.with_help} with help."]
    for (track, level), count in sorted(stats.by_track_level.items()):
        lines.append(
            f"- {track}, {level}: {count.without_ai} without AI, {count.with_help} with help"
        )
    if stats.recall_answered:
        lines.append(f"Recall: {stats.recall_correct} of {stats.recall_answered} answers correct.")
    return "\n".join(lines)


def _catalogue(content: ContentBundle) -> str:
    lines = ["Exercises (ref: the id):"]
    lines += [
        f"- {ex.id}: {ex.meta.title} ({ex.meta.track}, {ex.meta.level}, pattern: {ex.meta.pattern})"
        for ex in content.exercises.values()
    ]
    lines.append("Recall tracks (ref: the track's name):")
    lines += [f"- {track}: {count} questions" for track, count in recall_tracks(content).items()]
    lines.append("Resources (ref: the id):")
    lines += [
        f"- {resource.id}: {resource.title} (topics: {', '.join(resource.topics)})"
        for resource in content.resources.values()
    ]
    lines.append("Course topics (ref: the topic id):")
    lines += [
        f"- {topic.id}: {content.courses[topic.course].meta.title} · {topic.meta.order} "
        f"{topic.meta.title}. {' '.join(topic.meta.summary.split())}"
        for topic in content.topics.values()
    ]
    return "\n".join(lines)

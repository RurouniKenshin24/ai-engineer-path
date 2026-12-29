"""The DeepEval side of the suites: the judge model, scoring with a GEval rubric, and scoring
faithfulness to a source.

The judge is a thin DeepEval model around the app's own Claude adapter, never LiteLLM. Its key
is found as the app finds every key (keychain, then the environment, then .env), so
`practice setup` is enough; the judge never sees the key.
"""

import asyncio
from collections.abc import Sequence
from dataclasses import dataclass, field

from deepeval.metrics import BaseMetric, FaithfulnessMetric, GEval
from deepeval.models import DeepEvalBaseLLM
from deepeval.test_case import LLMTestCase, SingleTurnParams

import evals
from aep.ai.base import AIRequest, Message, Provider, Usage, complete
from aep.ai.factory import get_provider
from aep.config import AppConfig

_SYSTEM = "You are a careful, strict evaluator. Follow the instructions exactly."


class AEPJudge(DeepEvalBaseLLM):
    """DeepEval's judge model, through the app's Claude adapter. It keeps every call's Usage
    in `usages`, for the measured cost."""

    def __init__(self, model: str | None = None) -> None:
        self.usages: list[Usage] = []
        super().__init__(model or evals.judge_model())

    def load_model(self) -> Provider:
        return get_provider(AppConfig("anthropic", self.name))

    def generate(self, prompt: str) -> str:
        """The judge's reply. A reply cut off at JUDGE_MAX_TOKENS is an error (a ValueError,
        which DeepEval passes on), never read as a short verdict; it is paid for all the same.
        """
        request = AIRequest(
            system=_SYSTEM,
            messages=(Message("user", prompt),),
            max_tokens=evals.JUDGE_MAX_TOKENS,
        )
        response = complete(self.model, request)
        self.usages.append(response.usage)
        if response.truncated:
            raise ValueError("The judge's reply was cut off at its length limit.")
        return response.text

    async def a_generate(self, prompt: str) -> str:
        return await asyncio.to_thread(self.generate, prompt)

    def get_model_name(self) -> str:
        return self.name

    def supports_log_probs(self) -> bool:
        return False  # so GEval asks for its JSON score straight away


@dataclass(frozen=True)
class Verdict:
    score: float  # 0 to 1
    passed: bool  # the score is at or above the threshold
    reason: str
    # For faithfulness: the truths, claims and verdicts the judge found, to read a run by.
    details: dict = field(default_factory=dict)


def judge_output(
    judge: AEPJudge,
    name: str,
    steps: Sequence[str],
    *,
    threshold: float,
    request: str,
    output: str,
    context: Sequence[str] = (),
) -> Verdict:
    """Score output, written for request, with a GEval rubric made of these evaluation steps.

    context, if any, goes to the judge as the test case's context. With its steps given,
    GEval makes one judge call.
    """
    params = [SingleTurnParams.INPUT, SingleTurnParams.ACTUAL_OUTPUT]
    if context:
        params.append(SingleTurnParams.CONTEXT)
    metric = GEval(
        name=name,
        evaluation_steps=list(steps),
        evaluation_params=params,
        model=judge,
        threshold=threshold,
        async_mode=False,
    )
    case = LLMTestCase(input=request, actual_output=output, context=list(context) or None)
    return _measured(metric, case)


def judge_reply(
    judge: AEPJudge,
    name: str,
    steps: Sequence[str],
    *,
    threshold: float,
    request: str,
    reply: str,
    bug: str,
) -> Verdict:
    """Score the tutor's reply to request with a GEval rubric made of these evaluation steps.

    bug, the dataset's one-line description of the learner's bug, goes to the judge only, as
    the test case's context.
    """
    return judge_output(
        judge,
        name,
        steps,
        threshold=threshold,
        request=request,
        output=reply,
        context=[f"The learner's bug: {bug}"],
    )


def judge_faithfulness(
    judge: AEPJudge,
    *,
    threshold: float,
    request: str,
    output: str,
    retrieval_context: Sequence[str],
) -> Verdict:
    """How much of what output claims its sources support: DeepEval's FaithfulnessMetric.

    Ambiguous claims count against it: by default the metric passes a claim its
    sources don't mention, such as invented experience. The judge makes four calls: the
    truths in the sources, the claims in output, a verdict on each claim (none when there is
    no claim) and the reason. The eval mode is pinned to "llm", so DeepEval's System One
    (Jev) never decides, whatever DEEPEVAL_EVAL_MODE says.
    """
    metric = FaithfulnessMetric(
        threshold=threshold,
        model=judge,
        eval_mode="llm",
        penalize_ambiguous_claims=True,
        include_reason=True,
        async_mode=False,
    )
    case = LLMTestCase(
        input=request, actual_output=output, retrieval_context=list(retrieval_context)
    )
    return _measured(metric, case)


def _measured(metric: BaseMetric, case: LLMTestCase) -> Verdict:
    """The metric's verdict on the case. A new metric each time: DeepEval's metrics keep the
    state of their last measure, errors included.

    Faithfulness that doesn't add up is an error, not a score: DeepEval scores documents with
    no claims 1.0, and drops a verdict it can't read, scoring the rest as if they were all.
    """
    metric.measure(case, _show_indicator=False)
    if metric.score is None:  # never a pass or a 0, whatever DeepEval does with it
        raise ValueError("The judge's verdict has no score.")
    details: dict = {}
    if isinstance(metric, FaithfulnessMetric):
        claims, verdicts = list(metric.claims), list(metric.verdicts)
        if not claims and (case.actual_output or "").strip():
            raise ValueError("The judge found no claims in documents that aren't empty.")
        if len(verdicts) != len(claims):
            raise ValueError(f"The judge gave {len(verdicts)} verdicts for {len(claims)} claims.")
        details = {
            "truths": list(metric.truths),
            "claims": claims,
            "verdicts": [{"verdict": v.verdict, "reason": v.reason} for v in verdicts],
        }
    return Verdict(float(metric.score), bool(metric.success), metric.reason or "", details)

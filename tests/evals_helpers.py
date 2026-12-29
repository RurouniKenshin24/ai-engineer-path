"""What the eval-suite tests share: tests/test_evals_plumbing.py and tests/test_evals_prep.py.

Each of those files wraps the three set-up functions here in its own fixtures.
"""

import json
import socket
from pathlib import Path

import pytest
from fakes import FakeProvider

from aep.ai.base import AIResponse, Done, TextDelta, Usage
from aep.ai.capabilities import DEFAULT_MODELS
from evals import prep, run

REPO = Path(__file__).resolve().parents[1]
CLAUDE = DEFAULT_MODELS["anthropic"]  # the tutor's model, and the judge's unless changed
HAIKU = "claude-haiku-5-5"  # a judge on another model
TUTOR_USAGE = Usage(input_tokens=1_000, output_tokens=200)


def refuse_network(monkeypatch) -> None:
    """Every socket connection and name lookup fails, so a hidden call fails the test."""

    def refuse(*args, **kwargs):
        raise OSError("a plumbing test tried to use the network")

    monkeypatch.setattr(socket.socket, "connect", refuse)
    monkeypatch.setattr(socket.socket, "connect_ex", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


def refuse_providers(monkeypatch) -> None:
    """Fail the test if either suite's runner builds a provider (which reads a key)."""

    def refuse(cfg):
        raise AssertionError(f"a provider was built for {cfg}")

    monkeypatch.setattr(run, "get_provider", refuse)
    monkeypatch.setattr(prep, "get_provider", refuse)


def import_judge(monkeypatch, tmp_path):
    """evals.judge (skipped without DeepEval), with tmp_path as the working folder and no
    AEP_JUDGE_MODEL."""
    pytest.importorskip("deepeval")
    from evals import judge

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("AEP_JUDGE_MODEL", raising=False)
    return judge


class UsageProvider(FakeProvider):
    """A FakeProvider for the default Claude model whose replies report token usage."""

    model = CLAUDE

    def __init__(self, replies, usage=TUTOR_USAGE):
        super().__init__(replies)
        self.usage = usage

    def stream(self, req):
        self.requests.append(req)
        reply = self.replies.pop(0)
        yield TextDelta(reply)
        yield Done(AIResponse(reply, usage=self.usage))


class FailingProvider(UsageProvider):
    """A UsageProvider whose queue can hold an exception, raised for that request."""

    def stream(self, req):
        if isinstance(self.replies[0], BaseException):
            self.requests.append(req)
            raise self.replies.pop(0)
        yield from super().stream(req)


def judged(score, reason="Grounded in the failing test."):
    return json.dumps({"reason": reason, "score": score})


def faithful_replies(*verdicts: str) -> list[str]:
    """The faithfulness metric's four judge replies: truths, claims, verdicts and a reason."""
    claims = [f"Claim {n}." for n in range(len(verdicts))]
    return [
        json.dumps({"truths": ["The candidate built an order-routing service."]}),
        json.dumps({"claims": claims}),
        json.dumps({"verdicts": [{"verdict": v, "reason": "Why."} for v in verdicts]}),
        json.dumps({"reason": "Mostly supported by the resume."}),
    ]


def written(results: Path) -> dict:
    """The one results file a run wrote."""
    (path,) = results.glob("*.json")
    return json.loads(path.read_text(encoding="utf-8"))

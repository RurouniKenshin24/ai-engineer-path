"""The eval suites, tutor and prep, run with DeepEval (the `evals` dependency group). See
README.md here.

Importing this package turns off every network path DeepEval has, before any module here
imports deepeval: only the judge's calls leave the machine, through the app's own Claude
adapter. deepeval reads its settings from the environment again whenever the environment
changes, so these stay set for the whole process.
"""

import os

from aep.ai.capabilities import DEFAULT_MODELS, above_model_cap, model_cap_message
from aep.errors import AEPError

# Each setting, and the outbound path it closes, is listed in evals/README.md.
DEEPEVAL_ENV = {
    "DEEPEVAL_TELEMETRY_OPT_OUT": "1",  # usage telemetry to PostHog
    "DEEPEVAL_UPDATE_WARNING_OPT_IN": "0",  # the version check against PyPI on import
    "DEEPEVAL_DISABLE_DOTENV": "1",  # no loading .env (it may hold keys) into os.environ
    "DEEPEVAL_DISABLE_LEGACY_KEYFILE": "1",  # no reading a Confident AI key from .deepeval/
    "OTEL_SDK_DISABLED": "true",  # confident-trace never starts, so no OTLP export
    "CONFIDENT_TRACING_ENABLED": "NO",  # and deepeval exports no traces
}
# Every Confident AI path (test-run uploads, trace export, the dataset, metric and prompt
# APIs) needs this key; without it they are all off.
CONFIDENT_KEY = "CONFIDENT_API_KEY"
JUDGE_MODEL_VAR = "AEP_JUDGE_MODEL"
# The length limit of every judge reply, thinking included, in both suites: above
# what DeepEval's claims and verdicts take, so a long list isn't cut off.
JUDGE_MAX_TOKENS = 16_000


def go_offline() -> None:
    """Set DEEPEVAL_ENV and drop the Confident AI key from this process's environment."""
    os.environ.update(DEEPEVAL_ENV)
    os.environ.pop(CONFIDENT_KEY, None)


def judge_model() -> str:
    """The judge's Claude model: AEP_JUDGE_MODEL, or the app's default Claude model.

    Raises AEPError for a model above the app's cap (capabilities.above_model_cap), as the
    app refuses one.
    """
    model = os.environ.get(JUDGE_MODEL_VAR) or DEFAULT_MODELS["anthropic"]
    if above_model_cap(model):
        raise AEPError(
            model_cap_message(model), hint=f"Unset {JUDGE_MODEL_VAR}, or set it to another model."
        )
    return model


go_offline()

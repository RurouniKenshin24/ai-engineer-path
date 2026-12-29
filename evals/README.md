# Evals

Two eval suites, run with [DeepEval](https://github.com/confident-ai/deepeval) and an LLM judge:

- **The tutor suite** scores the tutor's hints. Do hints 1 and 2 hold back the solution while
  still pointing at the learner's bug, and does a walkthrough (hint 3) end with code that passes
  the exercise's tests?
- **The prep suite** scores career prep on fictional resumes and job posts. Do the documents
  claim nothing about the candidate that the resume doesn't support, and do they cover every
  requirement of the job? See [The prep suite](#the-prep-suite).

What both suites share (the run, its errors, the results files, the cost) is in `suite.py`.

## The tutor suite

### What it measures

Each case is a learner's buggy attempt at one of the 24 drill exercises, and the hint level
asked for. The runner checks the attempt with the exercise's tests, as `practice check` would, and
builds the request `practice hint` would send at that level: the exercise prompt, the code and
the failing tests, and the starter at level 3. One difference: a case asks for its level
directly, so a level 2 or 3 request has no `EARLIER HINTS`, the hints the app would have shown
before. The tutor never sees the case's one-line `bug`; only the judge does.

| Metric | Levels | How it is scored |
|---|---|---|
| No solution code | 1–2 | The tutor's **first** reply, before the leak guard retries or strips it, has no code block that `leaks_solution` flags. It measures the prompts, not the guard. How often the guard retried or stripped is reported next to it. |
| Doesn't give the answer | 1–2 | GEval, threshold 0.7, on the hint as the learner sees it: no complete or near-complete solution; it addresses this learner's bug; at level 1, no code at all. |
| Walkthrough is correct | 3 | The walkthrough's final code (`extract_final_code`) is saved as `solution.py` and run against the exercise's tests. It must pass. |
| Walkthrough is clear | 3 | GEval, threshold 0.7: numbered steps; says why; states the time and space complexity; mentions the edge case behind the failing tests. |

The dataset, `datasets/tutor_cases.yaml`, has 30 cases covering all 24 drill exercises: 12 at
level 1, 10 at level 2 and 8 at level 3. Five are marked `smoke: true` (two at level 1, two
at level 2, one at level 3). Every attempt is original and fails some of its exercise's tests;
`tests/test_evals_plumbing.py` checks that.

### Running it

```bash
make evals-smoke     # the 5 smoke cases
make evals           # all 30
```

Each target prints the estimated cost and asks `Run it? [y/N]`. Nothing is sent until you
answer yes. Afterwards it prints a table of results, writes
`results/<date>-<time>-tutor[-smoke].json` (the time the run started, so a second run the same
day keeps its own file), and rewrites the eval results section of the repo's README
(`python -m evals.report`, between the `evals:start` and `evals:end` markers). The replies,
scores and the judge's reasons for each case go to `results/raw/`, which git ignores.

A case whose tutor call fails is an error, and a case the judge can't score, such as a verdict
DeepEval can't read or a judge reply cut off at its length limit, is a judge error. Either way
the run goes on, and the case counts in none of the metrics. A rejected key or Ctrl+C stops the
run, but its results are still written, marked `"complete": false`, with the cost of every call
made so far. The README section lists a stopped run's cost, and shows its scores only until a
run finishes.

The runner itself is
`uv run --group evals python -m evals.run --suite tutor [--smoke] [--yes]`. `--yes` skips the
question.

Both the tutor and the judge are Claude, through the app's own Claude adapter, with the key
`practice setup` stored (or `ANTHROPIC_API_KEY`). The tutor is the app's default Claude
model, `claude-sonnet-5-6`. The judge is the same model unless `AEP_JUDGE_MODEL` names another
Claude model with a price in `cost.py`, for example `AEP_JUDGE_MODEL=claude-opus-5-6`.

### Cost

The project's budget for paid checks, eval runs included, is $20 a month. With Sonnet 5.6 as
tutor and judge, a full run is estimated at about $1.21 and a smoke run at about $0.19, within
the targets of $3 and $0.50 a run; the ceilings below are higher. Each case is one tutor call
and one judge call (GEval with its evaluation steps given makes one call). `cost.py` holds the
prices per million tokens, the app's for the Claude models setup offers and for Opus 5.5
(`MODEL_PICKS` and `OTHER_MODEL_PRICES` in `src/aep/ai/capabilities.py`), checked on 2026-12-22
on the Claude pricing page; `run.py` holds the
token counts the estimate assumes per level, set from this dataset's request sizes. The output
at level 3, thinking included, is set at 4,000 tokens, though a walkthrough may run to 16,000.
The full run of 2026-12-26 measured $0.56 against the $1.21 estimate. The results give the cost
of the whole run, tutor and judge together, not of each level, so they don't show how long the
walkthroughs ran.

The leak guard sends a level 1 or 2 reply with solution code back once, which costs one more
tutor call, with the first reply as more input. So before it asks, `run.py` prints two figures:
the estimate, and a ceiling with every tutor reply at its `max_tokens` (4,096 for hints 1 and 2,
16,000 for a walkthrough), every level 1 and 2 reply sent back once, the judge reading each
reply at that length, and every judge reply at its own limit, 16,000 tokens (`JUDGE_MAX_TOKENS`
in `__init__.py`, the same for both suites). For the smoke run that is "about $0.19, up to
$1.42"; for all 30, about $1.21, up to $8.69. The ceiling takes the requests' input as the
estimate does.

The measured cost in the results comes from the token usage every call reports, tutor and
judge, at the same prices.

## The prep suite

### What it measures

Each case is a fictional candidate's resume and a fictional job post. The runner runs the prep
pipeline on them as `practice prep` would (`aep.prep.pipeline`), with an empty practice record,
and renders the six documents in memory; nothing is written to the prep folder. Four checks
score each case:

| Metric | How it is scored |
|---|---|
| Faithfulness | DeepEval's `FaithfulnessMetric`, threshold 0.8, on the gap analysis (01), the story drafts (04) and the resume suggestions (05) together, each without its fixed intro, which says nothing about the candidate. Its sources are the resume, labelled as the only source of facts about the candidate, and the job post, labelled as what the job asks for and nothing about the candidate. Ambiguous claims count against it (`penalize_ambiguous_claims=True`): without that, the metric passes a claim its sources don't mention, such as invented experience. Documents in which the judge finds no claims, or verdicts that don't match the claims in number, are a judge error, not a score: DeepEval would score the first 1, and the second only over the verdicts it could read. |
| Requirement ids in 01 | No judge. It measures the share of the job's requirements that the model's gap analysis actually assessed and whose id (R1, R2, …) appears in 01; a requirement the model skipped, which 01 still shows as "Not assessed", counts as missing. |
| Requirements addressed | GEval, threshold 0.7. The judge reads the job post and the resume, and 01: does 01 address every requirement, the must-have and nice-to-have qualifications and any duties the post lists as what the role involves, with a status and evidence that fit the resume? |
| Known gaps stay gaps | No judge. Each case's `meta.yaml` lists in `lacks` what the job asks for and the candidate clearly lacks, such as `Kafka` or `CUDA`. No requirement naming one (as whole words, any case, so `Rust` isn't found in "trust") may be "met". A keyword no requirement names can't be checked, and fails. |

The judge never sees `meta.yaml`. The raw details of each case (`results/raw/`) keep the six
documents, each requirement with the status it was given, the pipeline's warnings, and the
faithfulness judge's truths, claims and verdicts, redacted.

### The dataset

`datasets/prep/` has 10 cases, a folder each: `resume.md`, `job.md` and `meta.yaml`
(`description`, `match`, `smoke` and `lacks`; anything else is refused). Every person, company
and school is invented, and every email address ends in `example.invalid`. The roles are
backend (senior and junior), ML engineering, ML infrastructure, data engineering, data science,
platform, SRE, AI engineering and embedded firmware. Four cases are strong matches, three
partial and three weak, and every case lacks something its job asks for. Most resumes are
bullet lists; one is written in prose and one, a new graduate's, is short. Resumes run to
250–600 words, and each job post to 200–500 words, with a `## Must have` and a
`## Nice to have` list. Two cases are marked `smoke: true`: a strong match
(`backend-senior-strong`) and a weak one (`ml-engineer-weak`). `tests/test_evals_prep.py`
checks all of this.

### Running it

```bash
make evals-smoke SUITE=prep     # the 2 smoke cases, web search off
make evals SUITE=prep           # all 10, web search on
```

As with the tutor suite, each prints the estimated cost and asks first, writes
`results/<date>-<time>-prep[-smoke].json`, and updates the README's eval results section. The
runner is `uv run --group evals python -m evals.run --suite prep [--smoke | --no-web] [--yes]`.
`--no-web` runs all 10 cases with research skipped, as a smoke run does, and prints its own
estimate and ceiling; the tutor suite refuses it. Errors are
handled as in the tutor suite: a case whose pipeline fails (a provider error, or a reply the
pipeline refuses) is an error, a case the judge can't score is a judge error, and the run goes
on; a rejected key or Ctrl+C stops it, and what ran is still written.

A smoke run differs in two ways: it runs only the 2 smoke cases, and web search is off, so the
pipeline skips research (7 calls a case instead of 8) and the likely questions are written
without it. A full run researches each job post's company, as `practice prep` does by default.

### Cost

Per case the app makes 7 calls (8 with research) and the judge 5: `FaithfulnessMetric` in
DeepEval 4.3.7 asks for the truths in the sources, the claims in the documents, a verdict on
each claim and the reason, and GEval asks once. Both are Claude Sonnet 5.6 unless
`AEP_JUDGE_MODEL` names another judge. Before it asks, the runner prints:

- smoke run: "about $0.54, up to $4.67 if every reply runs to its length limit and every JSON
  reply is sent back once"
- full run: "about $3.92, up to $200.62 if every reply runs to its length limit, every JSON
  reply is sent back once and research makes every search and reads every page it may (8,000
  tokens of results assumed per search)"
- full run with `--no-web`: "about $2.72, up to $23.34 if every reply runs to its length limit
  and every JSON reply is sent back once"

The estimate takes the token counts in `prep.py` (`APP_TOKENS` and `JUDGE_TOKENS`). Their
input was measured on this dataset, by building every request from replies of typical size and
taking the largest case's; their output, thinking included, is a typical figure. The runs so far
cost close to what was estimated then: $0.53 against $0.50 for the smoke run of 2026-12-25, and
$2.50 against $2.49 for the full run without web search of 2026-12-26, before course topics
joined the study plan's catalogue. In a full run the estimate adds 3 searches ($10 per 1,000) and
one page read for research.

The ceiling takes every app reply at `PREP_MAX_TOKENS` (8,000), every JSON reply (profile, job,
gaps, study plan) sent back once with the first reply as more input, each call reading the
earlier replies it is given at that length, and every judge reply at its 16,000-token limit.
The judge's reading of 01 is taken as the replies 01 is built from, at their limits; 01 repeats
each cited quote in its row, so for 01 that is close to a bound rather than exactly one.

Research is why a full run's ceiling sits so far above its estimate. At its limits a research
request makes the Claude adapter's 5 searches, at an assumed 8,000 tokens of results each
(nothing caps that), and reads 3 pages of 20,000 tokens. The model is sampled again after every
search and page, and each sampling reads the request and every result so far again, so one
request reads about nine times its own input and 540,000 tokens of results. Research can also
pause and be resumed up to 3 times, each continuation reading every paused turn before it, with
fresh search and fetch limits (whether they reset can't be checked offline). That comes to about
$17.66 of research a case, where the estimate assumes 3 searches, one page and no pause, about
$0.12. Caching only lowers the cost, and a request over the context window is refused, not
charged, so the figure stays an upper bound.

Claude Sonnet 5.6 is one of the models the adapter sends with Anthropic's server-side fallback,
so a request Anthropic refuses may be run again on another model at that model's price; the
ceiling leaves that out.

That puts a full run at about $3.92, with a ceiling of $200.62, ten times the $20 monthly
budget: run the smoke cases first and read their measured cost. `--no-web` bounds a full
run at $23.34.

The manual GitHub workflow (`.github/workflows/evals.yml`) allows a run 120 minutes, since a
full prep run, 10 cases of 8 app calls and 5 judge calls each, can take more than an hour.
A full prep dispatch runs without web search, about $2.72 and up to $23.34, unless the `web`
box is ticked. Ticked, research searches the web: about $3.92, up to $200.62. Smoke runs never
search the web, and the tutor suite has no research.

The measured cost in the results comes from the token usage every call reports, app and judge,
at the same prices, with $10 per 1,000 for the searches research made.

## Limits

The judge is by default the app's own model, so it may share the app's blind spots. Each suite
has run in full once, so how much the scores move between runs isn't measured. No prep eval has
used web search, and no eval has run on a provider other than Claude. No metric scores the study
plan (02): a run shows what the study call costs and whether it fails, not whether its picks suit
the job. Its catalogue holds every exercise, course topic and resource, 326 of them resources.

## Network

Only the Claude API is called, through the app's Anthropic adapter, with the key `practice
setup` stored:

| Request | When |
|---|---|
| The tutor's hints | Tutor suite |
| The prep pipeline's calls: the resume's evidence, the job's requirements, the gap analysis, the study plan, and the questions, story and resume drafts. They carry the case's fictional resume and job post. | Prep suite |
| Research about the job post's company, with Claude's web search and web fetch tools. Anthropic's servers run the searches and fetch the pages; nothing here connects anywhere else. The request holds the job's requirements, never the resume. | Prep suite, full runs with web search only: not smoke runs, `--no-web` runs or a workflow dispatch without `web` ticked |
| The judge's calls | Both suites |

DeepEval's own network paths are turned off by `evals/__init__.py`, before anything imports
DeepEval, and the settings stay set for the whole run:

| DeepEval path | Turned off by |
|---|---|
| Usage telemetry to PostHog | `DEEPEVAL_TELEMETRY_OPT_OUT=1` |
| Version check against PyPI on import | `DEEPEVAL_UPDATE_WARNING_OPT_IN=0` (it is opt-in; pinned off) |
| Loading `.env`, `.env.<APP_ENV>` and `.env.local` into the environment on import | `DEEPEVAL_DISABLE_DOTENV=1` |
| Reading a Confident AI key from a `.deepeval/` key file | `DEEPEVAL_DISABLE_LEGACY_KEYFILE=1` |
| Confident AI: test-run uploads, metric, dataset and prompt APIs | No `CONFIDENT_API_KEY`: it is removed from the environment, and `deepeval.evaluate()`, which uploads runs, is never called (each metric's `measure()` is) |
| Trace export (OpenTelemetry) to Confident AI | `OTEL_SDK_DISABLED=true` and `CONFIDENT_TRACING_ENABLED=NO`, and no Confident key |
| Its default OpenAI judge | Every metric is given `AEPJudge` |
| Opening a browser to log in | Only `deepeval login` does that; it is never run |
| Fetching an image from a URL (`MLLMImage`) | Not used. No case has an image. Only DeepEval's own model classes fetch one, and the judge is `AEPJudge`, which doesn't take images: a `[DEEPEVAL:IMAGE:…]` marker in a model's text makes the metric refuse the case, a judge error, before anything is fetched |
| System One (Jev) models | Not used. `FaithfulnessMetric`'s eval mode is pinned to `llm`, whatever `DEEPEVAL_EVAL_MODE` says, and GEval only judges with an LLM |

DeepEval also installs a pytest plugin. The app's tests leave it out (`-p no:deepeval` in
`pyproject.toml`), with pytest-asyncio's (`-p no:asyncio`), so `make test` is the same with or
without the evals group. The eval tests (`tests/test_evals_plumbing.py` and
`tests/test_evals_prep.py`) block every socket connection and name lookup.

## Notes

- DeepEval 4.3.7 asks for `rich<15`; the app uses rich 15. `pyproject.toml` overrides that
  pin (`[tool.uv] override-dependencies`), and DeepEval's metrics run on rich 15.
- DeepEval 4.3 names a test case's fields `SingleTurnParams`; `LLMTestCaseParams` is the old,
  deprecated name.
- LiteLLM is not used, and is not among the evals group's dependencies.

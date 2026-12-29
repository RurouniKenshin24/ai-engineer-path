# AI Engineer Path

[![CI](../../actions/workflows/ci.yml/badge.svg)](../../actions/workflows/ci.yml)

**Rebuild your coding recall. No AI first.**

A free, open-source terminal app for getting Python and algorithm skills back into your fingers:
short coding exercises in your own editor with real tests, recall questions on a spaced-repetition
schedule, and, if you want one, an AI tutor using your own API key.

## Who it's for

Experienced engineers, often senior or staff level, who have spent a year or two directing coding
agents and find their Python and algorithm recall has faded. Most interviews still test that,
often without AI. The app is for people preparing for them, especially for applied-AI, AI-platform
and backend roles. It assumes you know git and a terminal.

## What's in the app

- **24 drill exercises** (8 `python`, 6 `practical`, 10 `algorithms`; 8 easy, 12 medium, 4 hard),
  each checked by its own pytest file.
- **More than 400 recall questions** on Python, algorithms, AI engineering and system design:
  multiple choice, "what does this print?" and short answer; many come with the courses.
- **Two courses, AI engineering and System design:** short lessons, quizzes, skills tests, project
  ideas, coding exercises, and design prompts and interview problems with an optional AI review
  ([Course](docs/user-guide.md#course)).
- **An AI tutor**, optional, with your own key for one of five [providers](#providers): three
  levels of hints, unlocked by a real attempt, and answers to your questions.
- **Career prep**, optional, with the same key: a gap analysis, a study plan and interview drafts
  from your resume and a job post ([Career prep](docs/user-guide.md#career-prep)).
- **A shell** with slash commands, completion and a status line. One-shot commands work too.
- **Local progress:** what you solved without AI and with help, and your streak.
- **Links to courses, repositories and videos**, nearly all free ([RESOURCES.md](RESOURCES.md)).

## Quick start

You need [git](https://git-scm.com/) and [uv](https://docs.astral.sh/uv/). uv fetches Python 3.12
if you don't have it. From the clone to your first exercise takes under 10 minutes. The app is
developed and tested on macOS and should work on Linux. Windows isn't supported yet, because the
test runner relies on POSIX process groups.

```sh
git clone https://github.com/RurouniKenshin24/ai-engineer-path.git
cd ai-engineer-path
uv sync
uv run practice
```

`uv run practice` opens the shell. Type `/session` for a few recall questions and then your first
exercise, or `/next` to go straight to the exercise. Type `/` to see the commands.

To use the AI tutor and career prep, install your provider's library and run setup. For Claude:

```sh
uv sync --extra anthropic
uv run practice setup
```

Use `--extra openai` for OpenAI, OpenRouter or a LiteLLM proxy, `--extra gemini` for Gemini, or
`--extra all`. A plain `uv sync` later removes the library again, so keep the `--extra` when you
update. [Set up AI](docs/user-guide.md#set-up-ai) has the details.

## Daily routine

1. Open the shell and type `/session`.
2. Edit `workspace/<id>/solution.py` in your own editor. The task is in `PROMPT.md` beside it.
3. Save. The shell runs the tests again and shows what failed.
4. Stuck after a failed check? With AI set up, `/hint` gives a nudge first.
5. Check your progress with `/stats`.

[The daily routine](docs/user-guide.md#the-daily-routine) walks through a session.
The [user guide](docs/user-guide.md) has everything else in detail.

## Commands

| In the shell | What it does |
| --- | --- |
| `/session` | Up to five recall questions, then your next exercise. |
| `/next` | Open the next exercise, or the one you name. |
| `/check` | Run the tests on your solution. |
| `/recall` | Recall questions that are due, then new ones. |
| `/course` | The AI engineering and System design courses: lessons, quizzes, tests, projects and design reviews. |
| `/stats` | Exercises solved without AI and with help, your streak, your recall score and your course progress. |
| `/learn TOPIC` | Free courses, repositories and videos for a topic. |
| `/hint` | The next hint, once a check has failed: a nudge, the approach, then a walkthrough. Needs AI. |
| `/ask QUESTION` | Ask the AI tutor. Text that doesn't start with `/` does the same. Needs AI. |
| `/prep` | Prep documents for one job, from your resume and the job post. Needs AI. |
| `/model` | Show the AI provider and model, or switch to another provider whose key is stored. |
| `/solution` | The reference solution, once you have solved the exercise or used the walkthrough. |
| `/help`, `/quit` | List the commands; leave the shell (or press Ctrl+D). |

Outside the shell, run `uv run practice <command>`, such as `uv run practice check`.
[Commands](docs/user-guide.md#commands) lists every option.

## Providers

| Provider | Install | Status |
| --- | --- | --- |
| Claude (Anthropic) | `--extra anthropic` | tested (live), on `claude-sonnet-5-6`, 2026-12-22 |
| OpenAI | `--extra openai` | tested (live), on `gpt-6.2-sol`, 2026-12-25 |
| OpenRouter | `--extra openai` | tested (live), on `openai/gpt-6.2-sol`, 2026-12-25; web search through Exa |
| Gemini | `--extra gemini` | untested |
| LiteLLM proxy | `--extra openai` | untested |

**Untested** means only offline tests, with fake responses: it may not work against the real
service. Career prep has been tried only on `claude-sonnet-5-6`.
[Providers](docs/user-guide.md#providers) has key variables and models.

## Privacy & keys

- There is no telemetry and no update check. The drills make no network calls. Only AI requests
  go online, and only to the provider you chose. Career prep also fetches the job page you
  give it, with no cookies, keys or resume data.
- Nothing is sent until you say yes. The tutor asks once for each provider; career prep asks every
  run. Your resume goes only to your provider, and prep's web research is sent without it.
- Your key is kept in the system keychain, or read from an environment variable or a `.env` file,
  never from the config file. It is sent only to its own provider. Keys are taken out of what the
  app shows and stores.
- Gemini requests carry your Python version, which Google's library has no way to leave out.
- Your solutions, progress and prep documents stay on your machine
  ([Where your data lives](docs/user-guide.md#where-your-data-lives)).

[Privacy & keys](docs/user-guide.md#privacy--keys) says what each request holds,
how keys are redacted and how your code is run. To report a security problem, see
[SECURITY.md](SECURITY.md).

## Cost

- The drills are free. With AI, you pay your provider for what you use, plus its fee for any web
  search. The default Claude model, `claude-sonnet-5-6`, costs $2 / $10 per million tokens, input /
  output ([Choosing a model](docs/user-guide.md#choosing-a-model)).
- A career prep run makes about 8 requests. With `claude-sonnet-5-6` that is about $0.30, of which
  about $0.12 is the company research and its searches. At most, if every reply runs to its length
  limit and research makes every search and reads every page it may, a run costs about $19.01, and
  $17.73 of that is research ([Career prep](docs/user-guide.md#career-prep)).

## For developers

- [CONTRIBUTING.md](CONTRIBUTING.md): the dev tools, the checks and the rules for writing content.
- [evals/README.md](evals/README.md): the eval suites and how to run them.

## Eval results

Two eval suites score the app with an LLM judge. The tutor's asks: does a hint hold back the
solution, and does a walkthrough's code pass the tests? Career prep's asks: do the documents
claim nothing the resume doesn't support, and do they cover every requirement of the job?
[evals/README.md](evals/README.md) says how they work and how to run them. `make evals-smoke`
and `make evals` (with `SUITE=prep` for the prep suite) update this section.

<!-- evals:start -->
Full run of 30 cases on 2026-12-26: tutor `claude-sonnet-5-6`, judge `claude-sonnet-5-6`, 0 errors, 0 judge errors, cost $0.56.

| Metric | Levels | Cases | Pass rate | Mean score |
|---|---|---|---|---|
| No solution code | 1–2 | 22 | 100% | 1.00 |
| Doesn't give the answer | 1–2 | 22 | 91% | 0.89 |
| Walkthrough is correct | 3 | 8 | 100% | 1.00 |
| Walkthrough is clear | 3 | 8 | 100% | 0.90 |

The leak guard sent 0 first replies back and stripped code from 0. "No solution code" scores the first reply, before the guard.

Prep evals, full run without web search of 10 cases on 2026-12-26: app `claude-sonnet-5-6`, judge `claude-sonnet-5-6`, 0 errors, 0 judge errors, cost $2.50.

| Metric | Cases | Pass rate | Mean score |
|---|---|---|---|
| Faithfulness | 10 | 80% | 0.88 |
| Requirement ids in 01 | 10 | 100% | 1.00 |
| Requirements addressed | 10 | 90% | 0.72 |
| Known gaps stay gaps | 10 | 100% | 1.00 |

| Date | Suite | Run | Cases | Cost |
|---|---|---|---|---|
| 2026-12-26 10:10 | prep | full, no web | 10 | $2.50 |
| 2026-12-26 10:00 | tutor | full | 30 | $0.56 |
| 2026-12-25 16:21 | prep | smoke | 2 | $0.53 |
| 2026-12-22 20:55 | tutor | smoke | 5 | $0.09 |
<!-- evals:end -->

## Roadmap

Ideas for after the first release, not promises:

- An `/interview` mode: a full-screen built-in editor with a timer and no autocomplete.
- Java content: each exercise already names its language in `meta.yaml`, so another can be added.
- Checking the Gemini adapter and the LiteLLM proxy route against the real services, so they can
  lose the "untested" label.

## Credits and content

- The app is built on open-source libraries: Typer, Rich, prompt_toolkit, pydantic, keyring,
  platformdirs, watchfiles, pypdf, PyYAML, tomli-w and pytest; the `anthropic`, `openai` and
  `google-genai` SDKs; DeepEval for the evals; and uv, ruff, pre-commit and gitleaks.
- All exercise and recall text is original. An exercise may link the equivalent LeetCode problem
  in its metadata, but it never copies the problem's text.
- The courses, repositories and videos linked in [RESOURCES.md](RESOURCES.md) belong to their
  authors. The app only links to them.
- The code and content were written with Claude, in Claude Code, and a person reviewed every
  change. The commits Claude wrote carry a `Co-Authored-By` line.

## Licence

MIT, for both the code and the content. See [LICENSE](LICENSE).

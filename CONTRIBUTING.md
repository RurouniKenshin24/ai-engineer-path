# Contributing

Thanks for helping. This guide covers setting up the dev tools, the checks to run, the rules for
writing exercises, courses and their topics, recall questions and resources, how to add to what is
already there, and how to send your change as a pull request.

## Setting up

You need git and [uv](https://docs.astral.sh/uv/). From the repository root:

```sh
make setup
```

This runs `uv sync --all-extras --group dev`, which installs the app, every optional extra and the
dev tools (ruff, pre-commit), then `uv run pre-commit install`. That command adds a git hook that
runs on every commit:

- **gitleaks** scans the change for secrets: API keys, tokens and the like.
- **ruff-check** and **ruff-format** lint and format the Python code.

The first commit after `make setup` is slow. pre-commit builds gitleaks with Go 1.24.11, which it
downloads into its own cache. The hook pins that Go version (`language_version` in
`.pre-commit-config.yaml`) so that an older Go installed on the system isn't used, because it can't
build gitleaks. If you bump the gitleaks `rev`, check whether the pin needs bumping too.

When a hook fails, fix what it reports and commit again. Never skip the hooks with `--no-verify`.
To run them over every file at once:

```sh
uv run pre-commit run --all-files
```

## The checks

Run all three before you commit:

```sh
make lint test validate
```

| Target | Runs | What it checks |
| --- | --- | --- |
| `make lint` | `uv run ruff check . && uv run ruff format --check .` | Lint and formatting. Markdown files are excluded (`extend-exclude` in `pyproject.toml`), because ruff would reformat the code blocks in them. |
| `make test` | `uv run pytest` | The app's unit tests. Tests marked `live` are left out unless you ask for them. |
| `make validate` | `uv run practice dev validate` | The content folder (see below). |

`pytest` never collects the tests inside `content/` (`norecursedirs` in `pyproject.toml`). Those
belong to the exercises and only run through the app's checker.

### Checks that need the network or a key

- `uv run practice dev linkcheck` checks that every resource URL, LeetCode link and `https://`
  link in a course page still answers. It needs the network but no key. Run it when you add or
  change a link; CI also runs it weekly.
- `uv run pytest -m live` runs the live tests against the real providers. They are paid and use
  your own keys; a provider whose key isn't found is skipped.
- `make evals-smoke` and `make evals` each run one eval suite: the tutor's, or prep's with
  `SUITE=prep`. A smoke run has 5 tutor or 2 prep cases, a full run 30 or 10. Both are paid: each
  prints its estimated cost and asks first. Full prep searches the web (ceiling about $200). To run
  all 10 prep cases without search:
  `uv run --group evals python -m evals.run --suite prep --no-web`. See
  [evals/README.md](evals/README.md). The manual GitHub workflow searches the web only when its
  `web` input is ticked.

## Trying the app by hand

Point the app at scratch folders, so your own progress database and `workspace/` stay as they are:

```sh
export AEP_DATA_DIR="$(mktemp -d)" AEP_WORKSPACE_DIR="$(mktemp -d)"
uv run practice next
```

`AEP_CONTENT_DIR` points the app at another content folder, such as a copy you are experimenting
with.

## Where things are

The app's code is in `src/aep/`:

| Path | What it holds |
| --- | --- |
| `ai/` | The AI layer the tutor and career prep share: provider adapters, capabilities and fallbacks, keys and redaction, JSON replies. Also usage and cost, and the tutor with its prompts and solution guards. |
| `prep/` | Career prep: reading the resume and job post, the model requests and their prompts, and the documents. |
| `shell/` | The interactive shell: prompt, slash commands, questions and the file watcher. |
| `cli.py`, `app.py`, `services.py`, `setup_flow.py` | The `practice` command, the context a session is built from, every learner action, and `practice setup`. |
| `content.py`, `validate.py`, `resources.py`, `linkcheck.py` | Loading and checking the content folder, the resource list and its links. |
| `workspace.py`, `checker.py` | The learner's copies of exercises, and running their tests. |
| `progress.py`, `selection.py`, `srs.py`, `recall.py` | The local progress store, the choice of the next exercise, spaced repetition and grading recall answers. |
| `course.py` | Courses: finding topics, progress, and choosing and scoring questions. |
| `ui.py`, `render.py` | How output is shown and questions are asked. |
| `config.py`, `paths.py`, `errors.py` | Saved settings, where files live, and the errors shown to the user. |

The top-level folders:

| Folder | What it holds |
| --- | --- |
| `content/` | The exercises, courses, recall questions and resources. |
| `docs/` | The user guide. |
| `evals/` | The eval suites, their datasets and results. |
| `tests/` | The app's tests and their fixtures. |
| `.github/` | The CI workflows and Dependabot settings. |

## Where content lives

```
content/
  exercises/<track>/<id>/   meta.yaml, prompt.md, starter.py, reference.py, test_solution.py
  courses/<id>/course.yaml  one folder per course
  courses/<id>/NN-slug/     topic.yaml and the topic's pages, NN-page-slug.md
  recall/<track>.yaml       such as python.yaml, algorithms.yaml, ai-engineering.yaml
  resources.yaml
RESOURCES.md                generated from content/resources.yaml
```

The app never writes under `content/`. When a learner opens an exercise, the app copies the starter
to `workspace/<id>/solution.py` and the prompt to `workspace/<id>/PROMPT.md`.

## Checking content: `practice dev validate`

```sh
uv run practice dev validate          # the same as make validate
uv run practice dev validate --no-run # skip running any code; quicker
```

The `dev` commands are hidden from `practice --help`; `uv run practice dev --help` lists them. The
validator reports:

- a content folder that doesn't exist, rather than passing it as empty content.
- files that don't load or don't match their schema. This covers unknown fields, a bad id, track,
  level or type, a folder name different from the exercise or course id, a parent folder different
  from the track, a topic id that doesn't match its folder or its course's `topic_prefix`, and
  duplicate ids.
- exercise folders without a `meta.yaml`, and exercises missing `prompt.md`, `starter.py`,
  `reference.py` or `test_solution.py`.
- a `prompt.md` that isn't valid UTF-8 or has no `## Examples` section.
- a `leetcode_link` that doesn't start with `https://leetcode.com/problems/`.
- resource ids, in exercises, questions or topics, that aren't in `resources.yaml`.
- course folders without a `course.yaml`, and topic folders without a `topic.yaml`.
- two courses with the same `order`, `topic_prefix`, `recall_track` or `exercise_track`, or a
  course whose `exercise_track` is a drill track (`python`, `algorithms` or `practical`).
- topic orders that don't run 1, 2, 3 with no gaps in a course, or don't match the folder number.
- groups that leave a gap or overlap, a topic in no group, and, unless the course is a draft,
  groups that run past the last topic.
- a topic with more or fewer pages than its group allows, or a page that isn't valid UTF-8 or
  doesn't have exactly one `# ` heading, on its first line (headings inside code blocks don't
  count).
- a code block that is indented or inside a list or quote, or has a line wider than
  `MAX_FENCED_WIDTH`.
- anything in a topic folder besides `topic.yaml` and pages named `NN-page-slug.md`, such as
  `intro.md`: the app would never show it.
- a topic whose `prerequisites` aren't earlier topics of its course.
- a topic in a `lessons` group without an exercise in the course's `exercise_track`.
- a topic in a `problems` group that has an exercise, has no `text` diagram, or doesn't have
  exactly one design prompt, named for the topic and with 5 to 8 checklist items.
- a topic with fewer than 6 questions or with all of them at one level.
- a question naming a topic that doesn't exist or isn't of the course for its track, one with a
  `topic` on a track no course takes, and one with no `topic` on a course's recall track, even
  before the course has topics.
- two topics with the same slug (the id after its first hyphen), and a design prompt id used
  twice, in one topic or in two.
- a `reference.py` that fails any test, or a `starter.py` that passes them all. Both run through
  the same checker as a learner's solution. `--no-run` skips this step.

It prints each problem on its own line, then a table of counts by kind, track and level, then
`N problems`. It exits with 1 if there is any problem.

The test suite checks the repository's content too, in `tests/test_repo_content.py`:

- the content is valid.
- `RESOURCES.md` is up to date.
- the level mix is within bounds, once a kind has 20 or more items.
- no course's quiz gives answers away by length. This looks at its multiple-choice questions with
  `course: true`, where a tie counts as longest or shortest. Once a course has 20 of them, the
  answer is the longest choice in 15% to 35%, and the shortest in 15% to 35%. In any course, no
  topic has the answer longest, or shortest, in more than half of its questions.
- nor by reason clauses ("because", "since", "so that" and the like), in the same questions. No
  question has a reason on every wrong choice but not on the answer, or on the answer alone. Once
  20 of a course's choices give a reason, neither the answers nor the wrong choices give one less
  than half as often as the other.
- redaction leaves the content alone: no title, prompt, starter, reference solution, question or
  resource holds anything shaped like an API key, which the app would hide from the learner.

## Resources: `practice dev resources`

Resources live in `content/resources.yaml`. Each has:

- `id`, `title`
- `url`, which must start with `https://`
- `type`: `course`, `repo`, `video`, `blog` or `book`
- `cost`: `free` or `paid`
- `topics`: one or more
- an optional `note`

After editing the file, regenerate `RESOURCES.md` and commit both:

```sh
uv run practice dev resources          # rewrites RESOURCES.md
uv run practice dev resources --check  # writes nothing; exits 1 if RESOURCES.md is out of date
```

`--check` prints nothing and exits 0 when the file is current, so it suits CI or a quick check
before committing. The list favours free material, and `learn` shows free resources before paid
ones.

## Writing an exercise

An exercise is a folder `content/exercises/<track>/<id>/` with five files. The id looks like
`py-06-short-name`:

- the prefix matches the track: `py` for `python`, `pt` for `practical`, `al` for `algorithms`,
  `ai` for `ai` (the AI engineering course's exercises, as in `ai-01-token-budget`). Another
  course's exercises use its own track and id prefix, which is not its `topic_prefix` (see
  [Writing a course](#writing-a-course)).
- then a two-digit number.
- then lower-case words joined by hyphens.

The folder name must equal the id.

### `meta.yaml`

```yaml
id: al-06-count-islands
title: Count islands in a grid
track: algorithms            # python, practical, algorithms, ai or another course's track
pattern: BFS/DFS on grids
level: medium                # easy, medium or hard
est_minutes: 20              # 1 to 90
language: python
tags: [grid, graph, bfs, dfs]
leetcode_link: https://leetcode.com/problems/number-of-islands/   # optional
resources: [fcc-dsa-python, neetcode-roadmap]
```

- `resources` by track:
  - `python`: `python-docs-tutorial`
  - `algorithms`: `fcc-dsa-python` and `neetcode-roadmap`
  - `practical`: `fcc-system-design`
  - `ai`: the ones that fit its topic
- An algorithms exercise's `level` follows the linked LeetCode problem's label.

### `prompt.md`

- Start with `# <title>`, then a short, realistic scenario.
- Then these sections:
  - `## Task`.
  - `## Examples`: at least two, each with input and output. The validator requires this
    heading.
  - `## Constraints`: the input sizes.
- Give no hints about the approach.
- The wording is original.

### `starter.py`

Give the learner:

- the imports
- the exact signature
- any dataclasses or exception classes the tests import
- a docstring

The body is `raise NotImplementedError`.

### `reference.py`

An idiomatic, typed solution, with the same names as the starter. The validator runs it in place of
the learner's solution, so it must pass every test.

### `test_solution.py`

- **How many:** 5 to 10 tests that import from `solution`. Count test functions: a parametrised
  test counts once, however many cases it has.
- **Names:** name each test for the behaviour it checks, such as `test_empty_input_gives_empty_dict`.
  The learner sees the names of every failing test, and the message of the first one with what
  their code printed during it, so the name tells them what broke.
- **Coverage:** cover every behaviour the prompt promises: edge cases, malformed input, order,
  not mutating the input, and so on.
- **Self-contained:** the checker copies only `test_solution.py` and the solution, as
  `solution.py`, into a fresh temporary folder and runs pytest there. Helpers and data must
  therefore live inside the test file.
  - The run has no stdin.
  - Environment variables whose names contain `KEY`, `TOKEN`, `SECRET` or `PASSWORD` are removed.
  - Every `PYTEST_*` variable is removed and plugin autoloading is off
    (`PYTEST_DISABLE_PLUGIN_AUTOLOAD=1`), so a test can use only what pytest has built in.
  - A skipped test counts as failing, and a check passes only when at least one test ran. Don't
    skip tests.
  - Keep the test file itself quiet: what a failing test prints is shown to the learner as "Your
    output:", so it should come from their code.
  - The whole file must finish within 20 seconds, even against a slow wrong solution.

### Timing tests

A timing test should separate the target complexity from a naive one. Size its input so that:

- **a naive solution still finishes.** A solution of the wrong complexity should still finish,
  within about 5 seconds, and fail a clear assertion. If it ran into the checker's 20-second
  timeout instead, the learner would be told to look for an infinite loop, which is the wrong
  advice.
- **the limit is generous.** It is at least 10 times the reference's runtime on a laptop, and at
  least 10 times the runtime of the slowest fair solution you measure (see "Try it against wrong
  and fair solutions" below). A fair solution can be several times slower than the reference.
- **only the call is timed.** Time it with `time.perf_counter()` around the call alone, not around
  building the input.
- **the message explains.** The assertion message gives the size and the limit:
  `f"10,000 numbers took {elapsed:.2f}s (the limit is 0.1s)"`.

The shipped tests use:

- `al-01`: 10,000 numbers in 0.1 s
- `al-02`: 240,000 characters in 0.7 s, then 600,000 in 1.8 s
- `al-03`: 1,200 characters, then 12,000, each in 0.5 s
- `al-04`: 210,000 characters, nested 45,000 deep, in 0.5 s
- `al-06`: a 100×100 grid in 0.5 s
- `al-07`: 20,000 words in 0.25 s
- `al-08`: 15,000 bookings in 0.5 s
- `al-09`: 1,000 numbers, then 10,000, each in 0.1 s

`al-03` and `al-09` time a small input first. A brute force that is slower still, such as one that
recounts every substring, fails on it within a few seconds instead of running into the timeout on
the larger one. No single wall-clock size and limit gives every quadratic variant a 2× margin. A
staged test with a limit per stage, as in `al-02`, widens the margin, though a fast quadratic such
as a slice loop can still pass. `al-05` counts reads instead of timing: a 1,000,000-item list
subclass records the positions read, and a search may read at most 69 of them.

The `al-06` grid is also deep enough that a recursive depth-first search hits Python's recursion
limit. It is still small enough that a solution keeping "visited" cells in a list finishes and fails
the timing check.

### Laziness tests

Timing alone can miss a solution that reads the whole input up front. Count how much input the
solution pulls as well. For example, `py-05` feeds the solution a stream made from a generator of a
million lines. The stream counts the lines it has produced, and the test asserts that the first
result comes back after far fewer than all of them.

### Try it against wrong and fair solutions

Before you commit an exercise, write a few throwaway solutions and run the tests against each of
them. Don't commit these solutions.

- **"Classic mistake" solutions** must fail. Examples: off by one, ignoring malformed lines,
  mutating the input, recursion that is too deep, the wrong complexity, reading everything up front.
- **Fair alternative solutions** must pass. These are other correct approaches, written in a
  different but reasonable style.

If a mistake passes, add a test. If a fair solution fails, the tests are too strict, or they check
how the code is written rather than what it does: loosen them.

## Writing a course

A course is a folder `content/courses/<id>/`, such as `ai-engineering/`, holding `course.yaml` and
one folder per topic. The app lists courses in their `order`.

### `course.yaml`

| Field | What it holds |
| --- | --- |
| `id` | The folder's name: at least two characters, lower-case letters, digits and hyphens, starting with a letter. |
| `title` | The course's name, as shown in lists and headings. |
| `subject` | The name as it reads mid-sentence, as in "Test your AI engineering skills". |
| `order` | The course's place in the list, a whole number from 1. No two courses share one. |
| `draft` | `true` while the course is being written; `false` if left out. See [Draft courses](#draft-courses). |
| `topic_prefix` | One lower-case letter. Topic ids start with it, and learners can type it before a number, as in `t3`. No two courses share one. |
| `recall_track` | The recall track that holds the course's questions. No two courses share one. |
| `exercise_track` | The exercise track that holds its exercises, not a drill track, and its own. Required if any group is `lessons`. |
| `groups` | At least one run of topics, described below. |

A new track also has to be added to `ExerciseTrack` or `RecallTrack` in `src/aep/content.py`. The
course's exercise and question ids start with an id prefix that is its own thing, separate from
`topic_prefix`, and may be longer than one letter. Add it to both id patterns there, those of
`ExerciseMeta` and `RecallQuestion`.

### Groups and their kinds

Each group has `first` and `last` (topic numbers, both included), a `kind`, `pages` as
`[min, max]` pages for each of its topics, and an optional `title`, which heads its topics in the
course's topic list. The groups run from topic 1 with no gap or overlap. In a draft course the last
group may run past the last topic written.

| `kind` | Each topic has |
| --- | --- |
| `lessons` | An exercise in the course's `exercise_track`. |
| `problems` | No exercise. Exactly one design prompt, with an id starting `dp-` and the topic's prefix and number (`dp-s08-` for a topic `s08-...`) and 5 to 8 checklist items, and at least one `text` diagram on its pages. |

Both kinds need the questions described in [Questions and the
exercise](#questions-and-the-exercise).

### Draft courses

A learner doesn't see a course with `draft: true`: not the course, its topics, the questions on its
recall track or the exercises on its exercise track. Its resources stay. `--track` and the shell's
completion don't offer its tracks either. To work on one, set `AEP_SHOW_DRAFTS` to exactly `1`; any
other value leaves drafts hidden.

```sh
AEP_SHOW_DRAFTS=1 uv run practice course
```

`practice dev validate` checks draft courses with or without it.

## Writing a course topic

A topic is a folder `content/courses/<course id>/NN-slug/`, such as `01-llm-fundamentals/`, holding
`topic.yaml` and its lesson pages. The course's group for that number says how many pages it has.

### `topic.yaml`

| Field | What it holds |
| --- | --- |
| `id` | The course's `topic_prefix` plus the folder name: `t01-llm-fundamentals`. |
| `order` | The topic's number, matching the folder's. Orders run from 1 with no gaps in each course. |
| `title`, `summary` | The topic's name, and a sentence on what it covers, shown on the topic's first page. |
| `est_minutes` | 5 to 120. |
| `checked` | The date the pages' facts were last checked. |
| `prerequisites` | Ids of earlier topics, shown on the first page as "Before this: N · Title". Optional. |
| `prepare`, `resources` | Resource ids: to study first, and to read further. Each is listed with its title and address: `prepare` on the first page, `resources` as "Read more" on the last. Optional. |
| `exercise` | The id of the topic's exercise, in the course's `exercise_track`. A `lessons` topic has one; a `problems` topic has none. |
| `project` | `title`, `brief`, `skills` (at least one) and optional `stretch` goals. |
| `design_prompts` | Optional design questions: `id` (`dp-01-short-name`), `prompt` and a `checklist` of at least 3 points. The first and last pages offer to write a design for one, in a file named by its `id`, and the last page also offers an AI review of it against the checklist; the validator checks that ids are unique across all courses. Don't reword a released prompt's `id`, `prompt` or `checklist`, because learners' design files are named by id and reviewed against the checklist: add a new prompt instead. |

### Pages

- Name them `NN-page-slug.md`; they are read in name order. The file name is how the app remembers
  that a page was read, so renaming one makes it unread.
- Start each with its only `# ` heading; use `## ` below it.
- Keep each page to 300–600 words. Code blocks are Python, or `text` for diagrams.
- Start every code block at the left margin, not inside a list or quote. Each line in one is at
  most `MAX_FENCED_WIDTH` (78) cells wide, set in `src/aep/validate.py`, so that it shows whole at
  80 columns; a tab counts as spaces up to the next multiple of four.
- Follow each diagram with, or lead into it by, a sentence saying what it shows.
- Pages show at 80 columns, so use no images and don't let colour carry meaning.
- Teach concepts first and stay neutral between providers: a named product or API is one example
  among several, with a link to its official docs.
- Give facts that change, such as prices, limits and model names, only as examples, with a date.
- Run `uv run practice dev linkcheck` after adding a link. It checks the `https://` links in pages,
  those in inline code too, but not those in fenced code blocks.

### Questions and the exercise

- A topic's questions are recall questions with `topic: <topic id>`, on the course's
  `recall_track`: at least 6, on at least two levels.
- Add `course: true` to a question that relies on the lesson. It joins the general reviews only
  after a quiz or test has asked it, so nobody is quizzed on a lesson they haven't read.
- A `lessons` topic's exercise follows [Writing an exercise](#writing-an-exercise). It also uses
  only the standard library and gives the same result on every run.

## Writing recall questions

Questions live in `content/recall/<track>.yaml` under a top-level `questions:` list:

```yaml
questions:
  - id: py-r001              # py-, al-, ai- or a course's id prefix, then r and three digits
    track: python            # python, algorithms, ai-engineering or a course's recall_track
    level: medium
    type: output             # multiple_choice, output or short
    question: What does this print?
    code: |                  # optional; shown highlighted under the question
      print(sorted({3, 1, 2}))
    answer: "[1, 2, 3]"
    explanation: >-
      One to three sentences on why.
    resources: [python-docs-tutorial]
```

- **`multiple_choice`:**
  - 2 to 6 `choices`, and `answer` must be one of them. No two choices may be the same once case
    and spacing are ignored.
  - In the shell the learner picks with the arrow keys; `practice recall` numbers the choices.
  - Grading compares the text of the chosen answer. A typed response is matched against the
    choice texts first and only then read as a 1-based position, so numeric choices are safe.
- **`output`:**
  - The learner types what the code prints. Choose snippets whose answer doesn't depend on
    whitespace.
  - Grading ignores all whitespace, and case matters.
  - `'` and `"` count as the same quote, so `['a']` and `["a"]` match.
- **`short`:**
  - Case, extra spaces and one trailing full stop are ignored.
  - List other acceptable answers under `accept`. No other type may have it.

Every question on a course's recall track must name one of that course's topics in `topic`, so
write the topic before its questions. It may also have `course` (see
[Writing a course topic](#writing-a-course-topic)).

Rules:

- Use all three types across a set.
- An answer mustn't stand out by its length or by a reason clause: write the choices alike.
- Each question has an `explanation` of one to three sentences, shown after the answer, and at
  least one resource.
- Ask about stable facts, not implementation details that may change, such as small-integer
  caching.
- Run every code snippet under Python 3.12 and confirm the answer before you commit it.
- The wording is original.

## Levels and the overall mix

Every exercise and question is `easy`, `medium` or `hard`. Across each kind the mix should be about
35% easy, 50% medium and 15% hard. Once a kind has 20 or more items, `tests/test_repo_content.py`
checks these bounds:

- easy: 25–45%
- medium: 40–60%
- hard: 5–25%

## Adding to existing content

More explanation on a topic, another page, and more questions or exercises at any level are all
welcome. The app keeps each learner's progress under ids and file names, so adding is safe but
renaming is not.

- **Never rename or reuse an id or a page file.** That covers exercise ids and their folders,
  question ids, topic ids and folders, design prompt ids and page file names. A learner's solved
  exercises, review cards, read pages, design files and workspace copies are kept under them, and a
  rename loses that history for everyone.
- **Give a new item the next free id.** A new question takes one more than the highest id on its
  track, such as `sd-r142` after `sd-r141`. A new exercise takes the next number on its track.
- **Fix a question in place, but don't change what it asks.** Clearer wording, a better explanation
  or a corrected answer are fine. To ask something else, add a new question: the learners' review
  history belongs to the old one.
- **Add text to a page, or a page at the end.** Keep a page to 600 words; past that, add a page
  after the topic's last one. A page in the middle would mean renumbering the pages after it,
  which marks them unread. The topic's group in `course.yaml` sets how many pages it may have: 3
  to 5 for AI engineering and the system design building blocks, 5 to 7 for the system design
  interview problems. A topic at its maximum takes more text only within its pages.
- **Date what you checked.** When you change a fact, set the topic's `checked` to the day you
  checked it.
- **Keep the mix.** Add questions and exercises at any level, but keep each kind near the mix in
  [Levels and the overall mix](#levels-and-the-overall-mix). Write a course's multiple-choice
  choices alike, in length and in whether they give a reason. `make test` checks both; see
  [Checking content](#checking-content-practice-dev-validate).
- **Ask first for something new.** Open an issue before writing a new topic or course, to agree on
  its scope. Then follow [Writing a course](#writing-a-course) and
  [Writing a course topic](#writing-a-course-topic).

## Originality

- All lesson, project, exercise and recall text is original: nothing is copied from another course
  or from documentation.
- An exercise may link the equivalent LeetCode problem in `leetcode_link`, but it never copies the
  problem's text.
- Test data must be original too: don't reuse the example values published with a LeetCode
  problem.

## Commits

- Keep each commit to one topic and start its subject with a prefix, optionally with the area it
  touches in parentheses, such as `feat(course):` or `test(evals):`:
  - `feat:` for new features
  - `fix:` for bug fixes
  - `content:` for exercises, course topics, questions or resources
  - `docs:` for documentation
  - `test:` for tests
  - `ci:` for the CI workflows
  - `chore:` for tooling
- Run `make lint test validate` first. The pre-commit hooks run when you commit.

## Sending a change

`main` changes only through pull requests, and only the maintainer merges them.

1. Fork the repository, then make a branch for your change, such as
   `git switch -c content/caching-questions`.
2. Make the change and run `make lint test validate`. Commit as [Commits](#commits) describes.
3. Push the branch to your fork and open a pull request against `main`. Keep it to one topic, and
   fill in the checklist the template gives you.
4. CI runs the tests and a secrets scan. For a pull request from outside the project, the runs wait
   until the maintainer approves them.
5. Your branch must be up to date with `main` before it can be merged. If GitHub says it is out of
   date, click **Update branch**, or rebase onto `main` and push again.
6. The maintainer squash-merges it: your commits become one commit on `main`, named after the pull
   request. So title the pull request the way you would a commit, such as
   `content: add three hard questions on caching`.

Open an issue before a large change, such as a new topic, course or feature, so no work is wasted.
Report a security problem privately, as [SECURITY.md](SECURITY.md) explains, never in an issue or a
pull request.

By contributing, you agree that your contribution is licensed under the MIT licence, for code and
content alike.

# Using the app

The user guide for AI Engineer Path: the daily routine, every command, the courses, how progress
works, AI setup, the providers and models, career prep, where your data lives, and privacy and keys
in full. The [README](../README.md) is the short version: what the app is, how to install it, the
routine and commands in brief, the providers, a summary of privacy and cost, the eval results, and
the roadmap.

To install the app, follow the README's [Quick start](../README.md#quick-start). Windows isn't
supported yet.

- [The daily routine](#the-daily-routine)
- [Commands](#commands)
- [Course](#course)
- [How progress works](#how-progress-works)
- [Restarting an exercise](#restarting-an-exercise)
- [Set up AI](#set-up-ai)
- [Providers](#providers), with [Choosing a model](#choosing-a-model)
- [Career prep](#career-prep)
- [Where your data lives](#where-your-data-lives)
- [Privacy & keys](#privacy--keys)

## The daily routine

1. **Open the shell:** `uv run practice`. The banner shows your streak and how many exercises
   you have solved without AI.
2. **Start a session:** `/session`. You get up to five recall questions as a warm-up, then your
   next exercise. For multiple-choice questions, pick with the arrow keys and Enter, or type the
   choice's number and press Enter; for the others, type your answer. The exercise card looks like
   this:

   ```
   [py-01-group-by-status] Group log lines by status   (easy, ~10 min, no AI yet)
     edit: workspace/py-01-group-by-status/solution.py
     hints locked
   ```

3. **Write the code in your own editor.** Open `workspace/<id>/solution.py`. The task, with
   examples, is in `PROMPT.md` in the same folder.
4. **Save.** The shell notices the save and runs the tests. You see which tests fail, the first
   failure's message and the last lines your code printed during that test, so `print()`
   debugging works. To run them yourself, use `/check`. Stuck after a failed check? With AI set
   up, `/hint` gives a nudge first.
5. **Pass every test.** The report says whether you solved the exercise without AI. During a
   session, if another exercise fits in the time left, it says so and suggests `/next`.
6. **Check your progress** with `/stats`, then leave with `/quit` or Ctrl+D.

At the prompt, Ctrl+C clears the line. While a command is asking you something, Ctrl+C cancels
the command and takes you back to the prompt. While the tutor is answering, Ctrl+C stops the
answer.

## Commands

| In the shell | One-shot | What it does |
| --- | --- | --- |
| `/session [--minutes M]` | `practice session [--minutes M]` | Up to five recall questions, then the next exercise. `M` is how long you have (default 30). |
| `/next [--track T] [--level L] [--id ID]` | `practice next [--track T] [--level L] [--id ID]` | Open the next exercise, or the one you name. |
| `/check [ID]` | `practice check [ID]` | Run the tests on your solution; by default, the open exercise. `practice check` exits 0 only when every test passes. |
| `/recall [--track T] [--count N]` | `practice recall [--track T] [--count N]` | Recall questions that are due, then new ones; at most `N` (default 10). |
| `/course [TOPIC] [--course C] [--projects] [--test]` | `practice course [TOPIC] [--course C] [--projects] [--test]` | The courses, a page at a time. `--course` names one; `--test` also takes `--quick` and `--topics LIST`. Reviewing a design needs AI set up. See [Course](#course). |
| `/stats` | `practice stats` | Exercises solved without AI and with help, by track and level; your streak; recall score; your progress and last test in each course you have started. |
| `/learn TOPIC` | `practice learn TOPIC` | Free courses, repositories and videos for a topic, a resource id or a word from a title. |
| `/hint [ID]` | `practice hint [ID]` | The next hint for an exercise: a nudge, then the approach, then a full walkthrough. Needs AI set up. |
| `/ask QUESTION [--web] [--image F] [--pdf F]` | `practice ask "QUESTION" [--web] [--image F] [--pdf F]` | Ask the AI tutor. `--web` lets it search the web, and the pages it cites are listed after the answer (or a line says it cited none); `--image` and `--pdf` attach a file, and each can be given more than once. |
| `/prep [--resume PATH] [--job PATH_OR_URL]` | `practice prep [--resume PATH] [--job PATH_OR_URL]` | Prep documents for one job, from your resume and the job post; it asks for either one you leave out. Needs AI set up. See [Career prep](#career-prep). |
| `/model [PROVIDER [MODEL]]` | | Show the AI provider and model in use and where each key is found, or switch to a provider whose key is stored. |
| | `practice setup` | Choose the AI provider and model, store the key and test it. |
| `/solution [ID]` | `practice solution [ID]` | The reference solution, once you have solved the exercise or used the walkthrough. |
| `/help` | `practice --help` | List the commands. |
| `/quit` or Ctrl+D | | Leave the shell. |

Run the one-shot commands as `uv run practice <command>`, or activate `.venv` and type `practice`
alone.

- Exercise tracks (`next --track`): `python`, `practical`, `algorithms`, and each course's own:
  `ai` for AI engineering and `system-design` for System design. `/session`, and `/next` without
  `--track` or `--id`, never pick a course's exercise.
- Recall tracks (`recall --track`): `python`, `algorithms`, `ai-engineering`, `system-design`.
- Levels (`--level`): `easy`, `medium`, `hard`.
- `practice` with no command opens the shell. If its input or output isn't a terminal, it prints
  the help instead.
- `practice --version` prints the version.
- In the shell, text that doesn't start with `/` is a question for the AI tutor, as with `/ask`.
  Without AI set up, the shell says so and points to `practice setup`. A command's name on its
  own, such as `next`, isn't sent: the shell asks "Did you mean /next?".
- In `/ask`, the question is the rest of the line as you typed it, apostrophes and all. Put a file
  name with spaces in quotes, or put a backslash before each space, as dragging the file into
  macOS Terminal does.

## Course

A course is a numbered series of topics, each with a few short pages, quiz questions and a project
idea. There are two:

- **AI engineering** has 15 topics, from LLM fundamentals to system design for LLM apps. Each has
  one coding exercise, and the last also has [design prompts](#designing-a-system).
- **System design** has 16 topics in two groups:
  - **Building blocks**, topics 1–4: estimates and scaling, data, caching and queues, and
    consistency and reliability. Each has one coding exercise.
  - **Interview problems**, topics 5–16: systems to design, from a URL shortener to a payment
    system with a ledger. Each has a design prompt and no exercise. See
    [Interview problems](#interview-problems).

`uv run practice course | cat` lists the topics of both. Courses work offline, without AI set up,
except for [reviewing a design](#designing-a-system). `/hint` and `/ask` need AI, as they do
everywhere.

### Choosing a course

`/course` in the shell, or `uv run practice course`, opens a course's menu. It first asks which
course, showing each course's number of topics and how many you have finished, or that you haven't
started it. **Back** leaves.

`--course` names the course instead, by its id or title in any case: `--course system-design` or
`--course "System design"`. A bare topic number, such as `3`, means a topic of the first course,
AI engineering, unless `--course` names another. A course's letter before the number means that
course's topic: `t3` is topic 3 of AI engineering, and `s8` is topic 8 of System design. Topic ids
start with the same letter. With `--course`, a topic of another course is refused.
`/course system-design` is still AI engineering's topic 15, System design for LLM apps. It says
so, and names `--course system-design` for the course.

### The course menu

- **Start, Continue or Review** a topic. "Start" opens the first page of the course. Once you have
  read a page, "Continue" opens your first unread page, in course order. When you have read every
  page, "Review" starts again from the first topic.
- **Learn a topic:** a list of the topics with your progress; the one you pick opens at its first
  unread page.
- **Test your AI engineering skills** (each course names its own subject): see
  [The test](#the-test).
- **Project ideas:** every topic's project: what to build, the skills it shows and stretch goals.
- **Leave the course.**

### Reading a topic

The reader shows one page at a time, headed with the topic and "page n of m", and marks each page
it shows as read. A topic's first page also says what it covers, the topics to read first ("Before
this") and resources to prepare with; its last page lists resources to read more, before its
choices. Choose "Next page", "Previous page" or "Back to the course menu". On a topic that has
design prompts, the first page also offers **Write a design**, so you can try one before you read
how it might be done. On the last page, "Next page" gives way to these choices:

- **Take the quiz.**
- **Open the exercise**, on a topic that has one. It opens as `/next --id` would, so you edit,
  `/check`, `/hint` and `/solution` as for any other exercise. Course exercises are in the course's
  own track, so you can also open one with `/next --track ai` or `/next --track system-design`.
  `/session` and a bare `/next` never pick one.
- **See the project idea.**
- **Write a design** and **Review my design (needs AI)**, on a topic that has design prompts. See
  [Designing a system](#designing-a-system).

### Interview problems

Topics 5–16 of System design each work through one problem, the way an interview would:

1. **Read the brief.** Page 1 describes the problem: who uses the system, how big it is and what it
   must not get wrong.
2. **Write your own design** before you read on. Choose **Write a design** on that first page, and
   write in the file it names, in `workspace/designs/`.
3. **Read the solution.** The following pages work through one design. Compare it with yours.
4. **Take the quiz** on the last page.
5. **Review your design.** **Review my design (needs AI)**, also on the last page, checks your file
   against the prompt's checklist.

The last page also has the project idea and **Write a design**, to go back to your file. The next
section says how design files and reviews work.

### Designing a system

A design prompt is a system to design in writing, with a checklist of what a good design covers.
The AI engineering topic System design for LLM apps has five, and each System design interview
problem has one.

**Write a design** asks which prompt, then shows it with its checklist and the path of your design
file, `workspace/designs/<prompt id>.md`. If there is no file yet, the app creates one from a
template: a title, the prompt and a `##` heading for each checklist item. It never overwrites a
file that is there. Write under the headings in your own editor. A design you wrote in
`workspace/course/system-design/`, where these files used to go, is still used where it is, unless
`workspace/designs/` has a file for the same prompt.

**Review my design (needs AI)** lists the prompts whose design file you have written in; a blank
file or an untouched template doesn't count. With none, it says so, names the folder and sends
nothing. A file of more than 20,000 characters, or one the app can't read, is refused with the
reason, and nothing is sent.

A review needs AI set up (see [Set up AI](#set-up-ai)). It is one request to your provider, holding
the prompt, its checklist and your design file. The answer streams in. The tutor is asked to mark
each checklist item met, partly met or missing and say why, then to name the two or three changes
that would help most. A last line says how many tokens the review used and about what that cost, or
that there is no estimate. The usual consent, redaction and cost apply (see
[Privacy & keys](#privacy--keys)). The app doesn't keep the review, so copy what you want to hold
on to.

### Quizzes and reviews

A quiz asks all of the topic's questions, due or not, then says how many you got right. Each answer
goes on the question's recall card, so it moves boxes as in [recall](#how-progress-works). A right
answer to a question that isn't due yet counts in your scores but doesn't move its box; a wrong one
sends it back to box 1.

Some of the AI engineering course's questions are ordinary `ai-engineering` recall questions, which
come up in your reviews whether or not you take the course. The others, and all of System design's,
belong to their course: they join `/recall` and the `/session` warm-up only after a quiz or a test
has asked them once. A `/session` warm-up takes at most 2 of them, so they don't crowd out the
rest; `/recall` has no such limit.

### The test

A test covers one course. From its menu, choose all topics or pick some (type their numbers, ids or
names, separated by commas), then a quick test (1 question per topic) or a full one (3 per topic);
either question also offers a way back to the course menu. A line before the first question says how
many there are and how to stop. The questions are asked whether or not they are due, and each answer
goes on its recall card.

At the end you see your score in each topic and overall, and up to three weakest topics, those with
the lowest share of right answers; a topic with every answer right is never listed. Then you can
start one of those lessons from its first page, or go back to the course menu. The results are
saved, and `/stats` shows the latest test. If you stop a test part way with Ctrl+C, the answers you
gave stay on their recall cards, but no test is saved.

### Going straight there

| Command | What it does |
| --- | --- |
| `/course 1`, `/course t1` or `/course llm-fundamentals` | Read a topic, given by number, by the course's letter and number, or by id or name (the id without `t01-`), from its first unread page. |
| `/course s5` or `/course url-shortener` | The same for a System design topic. |
| `/course --course system-design` | That course's menu, without asking which. |
| `/course --projects` | Every course's project ideas; add `--course C` for one course's, or a topic for only its own. |
| `/course --test` | A full test of every topic of a course; it asks which when there is more than one and `--course` names none. |
| `/course --test --quick --topics 1,2` | A quick test of the topics named, which must be of one course. |

`practice course` takes the same options. Without a terminal, such as when its output is piped, it
asks nothing: it prints the topics with your progress, for every course or the one `--course`
names, or every page of the topic you name, with the same summary and resources, and marks no page
read. `--projects` works there too; `--test` needs a terminal.

### Asking about a lesson

In the shell, once you have read a course page, `/ask` (or any text that doesn't start with `/`)
tells the tutor which page you read last: the request holds the topic's title and the page's title,
not the lesson's text, until you leave the shell. So quote the part you are asking about. The usual
consent, redaction and cost apply (see [Privacy & keys](#privacy--keys)). `practice ask` outside the
shell sends no page.

### Your progress

`/stats` has a section for each course you have started (a page read, a question of it answered or
a test of it), and for the first course when you have started none. Each shows the topics you have
finished (every page read and every question answered at least once), the pages read, and for each
topic the pages read, the questions you got right of those answered, and how you solved its
exercise, if it has one. A question counts by your last answer to it, wherever you were asked. The
course's last test is below, with its score in each topic.

## How progress works

- **Levels:** each track starts at easy. You move up a level after solving two exercises at your
  current level without AI, or once that level has no unsolved exercise left. `--level` overrides
  this.
- **Recall:** each question sits in one of five boxes. A right answer moves it up a box and waits
  1, 3, 7, 14 or 30 days, depending on the box. A wrong answer sends it back to box 1, due again the
  same day. [Course questions](#quizzes-and-reviews) join reviews only once a quiz or test has
  asked them. A quiz or test can ask a question before it is due; a right answer then leaves it
  where it is.
- **Hints:** hints for an exercise unlock once you have changed the starter code and a check has
  then failed. The check report tells you when that happens. Each `/hint` gives the next level: a
  nudge, then the approach, then a full walkthrough, which asks before it shows the solution.
  Before each hint the app runs your tests again, so the hint is about your code as it is now.
  A hint or an answer cut off at the length limit ends with a note that says so; a walkthrough
  cut off that way still counts as the third hint.
- **With help or without AI:** any hint, or a question you say is about the open exercise, counts
  as help with that exercise. Solve it after that and it counts as solved with help, not without
  AI. A general question, asking the AI about a recall answer or a
  [design review](#designing-a-system) doesn't count against an exercise.
- **Reference solutions:** `/solution` shows one only after you have solved that exercise or used
  its walkthrough.

## Restarting an exercise

The app never overwrites your code. Opening an exercise again leaves `solution.py` as it is and only
refreshes `PROMPT.md`. To start again from the starter code, delete the exercise's folder and open
it again:

```sh
rm -rf workspace/<id>
uv run practice next --id <id>
```

The progress record for that exercise stays: if it was solved, it stays solved.

## Set up AI

The AI tutor is optional, and it uses your own API key, so you pay your provider for what you use.

1. **Install your provider's library.** For Claude:

   ```sh
   uv sync --extra anthropic
   ```

   Use `--extra openai` for OpenAI, OpenRouter or a LiteLLM proxy, `--extra gemini` for Gemini,
   or `--extra all`. A plain `uv sync` later removes the library again, so keep the `--extra`
   when you update.
2. **Run setup:**

   ```sh
   uv run practice setup
   ```

   Choose the provider and the model (Enter takes the default; see
   [Choosing a model](#choosing-a-model)), then paste your key. It isn't shown as you type. Setup
   stores the key in your system's keychain, saves the provider and model in a config file, and
   makes one tiny call to check that they work.
3. **Use it.** After a check has failed, `/hint` gives the next hint. `/ask`, or any text that
   doesn't start with `/`, asks a question. After a recall answer, answer yes to "Ask the AI about
   this?" to go further; Enter skips it. In a course, **Review my design (needs AI)** reviews a
   [system design](#designing-a-system) you wrote. The first time, the app says what it sends and
   to whom, and asks before it sends anything.

Each hint, question or design review is one request to your provider, billed to your key. A hint
that comes back with solution code in it costs a second request, and a long web search with Claude
can take a few more. A web search adds the provider's own search fee.
`/model` shows what is in use and switches to another provider whose key is stored; run
`practice setup` again to change a key.

## Providers

| Provider | Install | Key variable | Default model | Status |
| --- | --- | --- | --- | --- |
| Claude (Anthropic) | `--extra anthropic` | `ANTHROPIC_API_KEY` | `claude-sonnet-5-6` | tested (live) |
| OpenAI | `--extra openai` | `OPENAI_API_KEY` | `gpt-6.2-sol` | tested (live) |
| OpenRouter | `--extra openai` | `OPENROUTER_API_KEY` | `openai/gpt-6.2-sol` | tested (live) |
| Gemini | `--extra gemini` | `GEMINI_API_KEY` | `gemini-helium` | untested |
| LiteLLM proxy | `--extra openai` | `LITELLM_API_KEY` | the one you name | untested |

- **Tested (live)** means automated tests cover the adapter offline, through the provider's own
  library with fake responses, and its live tests passed against the real API with a real key: a
  round trip, and a web search that cites its sources. Claude's passed on `claude-sonnet-5-6` on
  2026-12-22, and again on 2026-12-25. OpenAI's passed on `gpt-6.2-sol` and OpenRouter's on
  `openai/gpt-6.2-sol` on 2026-12-25, OpenRouter's web search going through Exa. These tests send
  short requests; career prep has been tried only on `claude-sonnet-5-6`.
- **Untested** means the adapter has the same offline tests, but no one has checked it against the
  real service, so it may not work. `practice setup` says so when you choose it.
- Web search is offered with every provider but a LiteLLM proxy; there the answer comes without
  it, with a note saying so. Whether images work on OpenRouter or a LiteLLM proxy depends on the
  model. A PDF that a provider can't take as a file is sent as its extracted text.
- On OpenRouter, a web search uses the Exa search engine and asks for at most 5 results. Exa keeps
  to that limit, where a model's own built-in search would ignore it. OpenRouter charges $0.007 for
  each Exa search, on top of the tokens (its price on 2026-12-25).
- A LiteLLM proxy needs its address, which setup asks for. Plain `http://` is accepted only for a
  proxy on this machine (`localhost`, `127.0.0.1` or `::1`); a proxy anywhere else needs `https://`.
- Setup takes any model name your provider offers, up to its Opus-level tier (see [Choosing a
  model](#choosing-a-model)). Claude requests ask for adaptive thinking, which an older Claude model
  may reject with an error. The walkthrough, questions and design reviews allow a reply of up to
  16,000 tokens, thinking included, so a model with a lower output limit may answer them with an
  error.

### Choosing a model

Each provider's default is a mid-priced model, cheaper than any premium one, so the tutor costs
less to run; you can pick a cheaper or a more capable one instead. `practice setup` lists these,
with the Default preselected, and "Another model" takes the name of any other model your provider
offers, up to its Opus-level tier. Prices are US dollars per million tokens, input / output, as
listed on the providers' own pages on 2026-12-22. Only the Claude, OpenAI and OpenRouter defaults
have been tried against the live APIs.

| Provider | Budget | Default | Premium |
| --- | --- | --- | --- |
| Claude | `claude-haiku-5-5`, $0.10 / $0.50 | `claude-sonnet-5-6`, $2 / $10 | `claude-opus-5-6`, $4 / $20 |
| OpenAI | `gpt-6-luna`, $0.10 / $0.50 | `gpt-6.2-sol`, $2 / $10 | none |
| OpenRouter | `openai/gpt-6-luna`, $0.10 / $0.50 | `openai/gpt-6.2-sol`, $2 / $10 | none |
| Gemini | `gemini-3.5-flash-lite`, $0.30 / $2.50 | `gemini-helium`, $1.50 / $7.50 | `gemini-4-carbon`, $4 / $20 |

- The app supports models up to each provider's Opus level, and refuses the ones above it: Claude
  Fable and Mythos, and OpenAI's Astra (on OpenRouter too). Setup asks for another name, `/model`
  says no, and a saved config or `AEP_MODEL` holding one stops with a message saying what to do.
- OpenAI and OpenRouter also list a Lower cost model between Budget and Default:
  `gpt-6.1-terra` (`openai/gpt-6.1-terra` on OpenRouter), at $1 / $5.
- Haiku 5.5's price is for prompts of up to 100,000 tokens. A longer one, such as a question with
  a large PDF, costs $0.50 / $2.50. On OpenAI, a request with more than 272,000 input tokens costs
  twice the input price and 1.5 times the output price.
- Opus 5.6 needs 30-day data retention on your Anthropic organization. Standard accounts have it;
  an organization or workspace without it gets an error for every request to it. The app then says
  so in plain words and suggests another model, such as `claude-opus-5-5` or `claude-sonnet-5-6`.
- Gemini 4 Carbon needs a paid key.
- Setup's three Gemini models think at the medium level. Any other Gemini model thinks as it does
  by default.

## Career prep

`practice prep`, or `/prep` in the shell, gets you ready for one job. It reads your resume and the
job post, and writes six Markdown files into a new folder under `prep/`:

| File | What it holds |
| --- | --- |
| `01-gap-analysis.md` | Each requirement of the job, marked Must, Nice or Duty (what the role involves), with how your resume meets it (met, partial or gap) and your resume's own words as evidence. Start here. |
| `02-study-plan.md` | Exercises, recall tracks, course topics and resources from this app for the gaps, with a command or link for each. A topic can be from either course, with its `practice course <topic id>` command. |
| `03-likely-questions.md` | Technical, behavioural and company questions, each with what a good answer covers. |
| `04-story-drafts.md` | Interview stories (situation, task, action, result) drafted from your resume. |
| `05-resume-suggestions.md` | Rewording and emphasis for this job. The model is asked never to add experience. |
| `sources.md` | Research on the company (products, recent news, interview process) and the pages it cites, or a note saying it couldn't search the web. |

Every document is a draft: check each line against your resume before you use it. Each piece of
evidence taken from your resume is kept only if the words it quotes are in your resume, and the run
lists any it dropped. What the model writes from that evidence isn't checked that way.

```sh
uv run practice prep --resume ~/Documents/resume.pdf --job https://jobs.lever.co/<company>/<id>
```

Leave out either option and prep asks for it: type a path or an address, or press Enter and paste
the text. Pasted text isn't kept in the shell's history. Prep needs AI set up (see
[Set up AI](#set-up-ai)).

**What it reads**

- **Your resume:** a `.txt`, `.md` or `.pdf` file, or a PNG, JPEG or WebP image. An image, or a
  scanned PDF with no text in it, is sent to your provider to be read.
- **The job post:** a file of the same kinds, pasted text, or the `https://` address of a public job
  page, such as a Greenhouse or Lever posting. A page that shows almost no text, as pages built with
  JavaScript do, is refused: paste its text instead.
- **LinkedIn:** the app never fetches LinkedIn pages. For your LinkedIn profile, use LinkedIn's
  "Save to PDF" on your profile and give prep that PDF as your resume. For a job posted on LinkedIn,
  copy the post's text and paste it.

**Privacy**

- Prep asks before it sends anything, every run, naming your resume, the job post, your practice
  counts and your provider.
- Your resume goes only to your provider. Prep refuses a model that searches the web on every
  request, whatever it is asked: an id ending in `:online`, starting with `perplexity/`, or with
  `-search-` in it.
- Only the company research searches the web, and it is sent without your resume: just the
  company, role, location and requirements.
- The app fetches a job page itself, over `https://` only, with no cookies, keys or resume data.
  It doesn't fetch an IP address on a private network or a `localhost` name, and it gives up
  after 30 seconds, however slowly the site answers. Looking up the site's address, and waiting
  for a proxy you have set up to open the connection, don't count toward the 30 seconds.
- The documents stay on your machine, in `prep/`, which git ignores, and only your user account
  can read them. Images and HTML that the model writes are turned into plain text, so opening a
  document doesn't load an image from the web. A link stays only if it goes to a site this run
  already uses: a page research cited, the job page, a learning resource, or a site your resume
  or the job post names. Any other link keeps its words, and a bare web address becomes just its
  site's name. Viewers don't agree on where an address with parentheses, quotes or "@" in it
  ends, so such a link loses its address too, even to one of those sites.
- Those protections have limits. A link that stays keeps its full address, so a job page or
  search result with planted instructions could get resume text into a link to its own site;
  nothing loads it unless you click it. An email address, or a site written in plain text without
  `http://`, `https://` or `www.` (such as `example.com/page`), stays as written, and your viewer
  may make it a link. A host name that resolves to a private address, such as a company's internal
  one, is still fetched.

**Cost.** A run makes about 8 requests to your provider, plus one for an image or a scanned PDF.
With Claude's default model, `claude-sonnet-5-6`, that is about $0.30, of which about $0.12 is the
company research and its searches. This is an estimate, from the token counts the prep eval
assumes; a long resume or a long search costs more. At most, if every reply runs to its length
limit and research makes every search and reads every page it may, a run costs about $19.01, and
$17.73 of that is research: each search's results are read again at every later step.

When a run ends, prep prints what it used and about what that cost, for example "This run used
41,200 tokens in and 9,800 out, and 5 web searches: about $0.31 at list prices." It adds up every
request of the run, at the prices setup lists and the provider's search fee: Claude and OpenAI
$0.01 a search, OpenRouter's Exa $0.007, and Gemini $0.014 (its 5,000 free searches a month
aren't taken off). Claude Opus 5.5 is priced too, though setup doesn't list it. For any other
model setup doesn't list, it gives the tokens and searches without a price. If a reply didn't say
what it used, the figures start with "at least". Gemini may bill more searches than it reports,
so when it searched, the searches and the cost say "at least". Your provider's bill is the real
figure.

## Where your data lives

- `workspace/` in the repository holds your solutions and, in `designs/`, the design files of
  every course. git ignores it.
- `prep/` in the repository holds the career prep documents, in a new folder for each run that
  only your user account can read. git ignores it.
- `progress.db` (SQLite) and the shell's command history are in your user data folder:
  `~/Library/Application Support/ai-engineer-path/` on macOS, `~/.local/share/ai-engineer-path/`
  on Linux.
- `progress.db` also keeps, redacted, the hints and the exercise questions and answers you saw,
  and for each course, the pages you have read and each test's date and scores.
- The AI settings (provider, model and a LiteLLM proxy's address, never a key) are in
  `config.toml` in your user config folder: `~/Library/Application Support/ai-engineer-path/` on
  macOS, `~/.config/ai-engineer-path/` on Linux. Only you can read the file.
- Environment variables move them: `AEP_DATA_DIR` for the progress folder, `AEP_WORKSPACE_DIR`
  for the workspace, `AEP_PREP_DIR` for the prep documents, `AEP_CONTENT_DIR` for the content and
  `AEP_CONFIG_DIR` for the config.
  Pointing the first two at a scratch folder lets you try things without touching your real
  progress. `AEP_PROVIDER`, `AEP_MODEL` and `AEP_BASE_URL` override what `practice setup` and
  `/model` saved; `AEP_BASE_URL` counts only for a LiteLLM proxy.

## Privacy & keys

There is no telemetry and no update check. `uv sync` downloads the dependencies when you install
or update.

**The drills make no network calls.** Exercises, checks, recall, the courses' lessons, quizzes and
tests, stats and `learn` all run on your machine; `learn` prints links but never fetches them. Only
AI requests go online: those of the AI commands and of a course's
[design review](#designing-a-system). They go only to the provider you chose, over HTTPS (or plain
http to a proxy on this machine). The one other request is career prep's: the app itself fetches
the `https://` job page you give it, with no cookies, keys or resume data. `practice dev linkcheck`,
a tool for maintainers, also checks the content's links; the app never runs it for you.

**What is sent, and when.** The tutor sends nothing until you say yes to a question that names
your provider and what is sent. It asks once for each provider and remembers every yes: switch to a
new one with `/model` or `practice setup`, and it asks before anything goes there; switch back to
one you agreed to before, and it doesn't ask again.
Each request holds the app's own instructions, plus:

- **A hint (`/hint`):** the exercise's task (`PROMPT.md`), your `solution.py`, the earlier hints
  you had for that exercise and the result of a fresh check. The walkthrough also sends the
  exercise's starter code.
- **A question (`/ask`, or text typed in the shell):** your question and any files you attach. If
  you say it is about the open exercise, also its task, your code and the result of a fresh check.
  After you have read a course page in the shell, also that page's topic title and page title,
  not the lesson's text.
  With `--web`, the provider runs the searches on its side, and Claude may also read whole pages.
- **"Ask the AI about this?" after a recall answer:** the recall question, its code or choices,
  the right answer and its explanation, your answer and whether it was right.
- **A design review (in a course):** the design prompt, its checklist and your design file, and
  nothing else of yours.
- **Career prep (`/prep`):** your resume and the job post; for the study plan, the app's list of
  exercises, resources and course topics (each topic's id, title and summary, with its course's
  title, for the courses the app shows) and your counts from `/stats` (exercises solved by track
  and level, and your recall score). Prep asks every run, naming both, your practice counts and your
  provider. Only its company research searches the web, and that request holds the job's company,
  role, location and requirements, never your resume.

The result of a check is each failing test's name and failure message, up to 3,000 characters in
all; a failure message can quote the test's code and the values it expects. When the tests can't run
to the end (they don't load, time out or stop part way), it is the end of pytest's output instead.
If every test passes, no hint is asked for, and a question says only that the tests pass. The
reference solution is never sent. The test file isn't attached, but when the tests can't run to the
end, pytest's output can quote lines of it, can show what your code printed, and usually includes
file paths on your machine. Before any of it is sent, the app writes your home folder as `~`, the
practice workspace as `<workspace>` and the temp folder as `<tmp>`, so those paths don't carry your
account name. A copy of your home folder inside another path, such as a backup drive's, is written
`<home>`.

When a hint with solution code in it, or a prep reply that isn't valid data, is asked for again, or
a long Claude web search continues, the request is sent again with the model's reply so far.
Setup's test request holds only "Reply with OK." and "ping". The provider's library adds its own
name and version to every request. The app tells the Anthropic and OpenAI libraries (used for
Claude, OpenAI, OpenRouter and a LiteLLM proxy) to leave out the headers that name your operating
system, CPU and Python version. Google's Gemini library has no way to leave out the Python
version, so Gemini requests still carry it. Nothing else is sent: not your other exercises, and
not your progress beyond the counts prep's study plan uses. What a provider keeps is
up to its own terms; the app asks OpenAI not to store responses.

**Keys.** `practice setup` stores your key in the system keychain, through the `keyring` library.
The app looks for a key there first, then in an environment variable (`ANTHROPIC_API_KEY` and the
others in [Providers](#providers)), then in a `.env` file in the repository, which git ignores (see
`.env.example`). The config file never holds a key. A key is sent only to its own provider: the
app ignores variables such as `ANTHROPIC_BASE_URL` or `OPENAI_BASE_URL` that would point the
provider's library somewhere else, and it reaches a LiteLLM proxy on this machine directly, never
through a proxy that `HTTP_PROXY` or the like names.

**Redaction.** The app takes anything shaped like a known provider key, and every key it has
found, out of what it shows and stores: its output, error messages, tracebacks, logs and the
shell's history. Before a review sends your design file, the app takes these out of it too: the
keys it has found and anything shaped like a provider key; `Bearer`, a space and 16 or more
letters, digits or any of `._~+/-`; and a value labelled `api_key`, `api-key`, `apikey`, `token` or
`secret`. The label doesn't follow straight on from a letter or digit; after it come `=`, `:`,
quotes or spaces, then 16 or more letters, digits, dots, underscores or hyphens, at least one of
them a digit. Capitals don't matter for `Bearer` or the labels. A secret in any other shape, such
as a GitHub token pasted on its own, is sent as written. The app doesn't redact anything else you
send: a key pasted into a question or into your code goes to the provider as it is. A key typed at
the shell's prompt shows on screen as you type it, though the history stores it redacted.

**Terminal controls.** What the app shows loses its control characters first, all but tabs and
line breaks. So a reply, a web page's title or a test's output can't send your terminal an escape
sequence that sets the clipboard, changes the window title or clears the screen.

**Your code.** Your solution runs in a separate process, with every environment variable whose
name contains `KEY`, `TOKEN`, `SECRET` or `PASSWORD` removed, so a test that prints the
environment shows no key. That keeps keys out of test output by accident; it isn't a sandbox. Your
code runs as you, with the app's Python, so code written to find a key could still open `.env` or
ask the keychain, and it can use the network.

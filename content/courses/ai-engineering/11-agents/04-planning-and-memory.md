# Planning and memory

## Planning

In a plain loop, every step is a small plan: the model looks at what it
knows and picks the next action. That suits tasks where each step depends
on the last result. Three other patterns are common.

- **Plan, then execute.** One call writes the whole plan up front. Code,
  or a cheaper model, runs the steps, and the planner is called again
  only when a step fails or a result changes what is needed. A written
  plan can be checked, or shown to a person, before anything runs, and
  steps that don't depend on each other can run in parallel. ReWOO (Xu et
  al., 2023) planned every tool call first, with placeholders for results
  not yet known, and reported about five times fewer tokens than an
  interleaved loop on HotpotQA, with slightly better accuracy. The risk is
  a plan written before any result arrives, so leave a way to replan.
- **A plan the agent keeps.** Some agents keep a to-do list in their
  state, through a tool they call to add, tick off and rewrite items. The
  list keeps a long run on track and shows a person what is left.
- **Reflection.** After an attempt, the model critiques it and tries
  again. Self-Refine (Madaan et al., 2023) had one model draft, critique
  and revise, and reported gains of about 20 points on average over seven
  tasks. Reflexion (Shinn et al., 2023) stored the model's written lessons
  from failed attempts for its later attempts, and reached 91% on the
  HumanEval coding benchmark. Reflection works best on a real signal,
  though: a failing test, a tool error, a validator's message. Without
  outside feedback, Huang et al. (2023) found that models struggled to
  correct their own reasoning, and sometimes made it worse.

```python
def plan_and_run(make_plan, run_step, task, max_plans=3):
    """Plan, run the steps, and replan with what failed, up to a cap."""
    done = []  # (step, ok, result) for every step run so far
    for _ in range(max_plans):
        failed = False
        for step in make_plan(task, done):  # [] means nothing left
            ok, result = run_step(step, done)
            done.append((step, ok, result))
            if not ok:
                failed = True
                break  # the next plan sees the failure
        if not failed:
            return done
    raise RuntimeError(f"no plan succeeded in {max_plans} tries")
```

## Memory

- **Working memory is the context.** Within a run, the model knows only
  what it is sent: the task, its own turns and every tool result. That
  grows with each step, costs more with each step (page 2) and eventually
  fills the context window. Keeping it small, by trimming old results or
  summarising, is the harness's job (topic 12, Agent harnesses).
- **Long-term memory lives outside the model,** in files or a database
  that the agent reads and writes through tools, or that your code loads
  into the prompt. The CoALA framework (Sumers et al., 2023) names three
  kinds: episodic, experience from earlier steps and runs; semantic,
  knowledge about the world and the agent itself; and procedural, how to
  act, held in the model's weights and in the agent's code. A large
  semantic store is usually searched like a RAG index (topic 10, RAG).

As of December 2026, for example, Anthropic's memory tool lets Claude read
and write files under `/memories` that your application stores;
LangGraph keeps a thread's state with a checkpointer and long-term memory
in a store; and OpenAI's Agents SDK has sessions that keep conversation
history across runs.

Memory brings risks of its own. A wrong fact, once saved, is trusted in
every later run. An instruction injected into memory outlives the page
that carried it. Saved personal data needs the care of any user data:
consent, access and deletion. Decide what may be written, who can read
it, and when it expires.

Sources: [Xu et al., ReWOO](https://arxiv.org/abs/2305.18323),
[Madaan et al., Self-Refine](https://arxiv.org/abs/2303.17651),
[Shinn et al., Reflexion](https://arxiv.org/abs/2303.11366),
[Huang et al., self-correction](https://arxiv.org/abs/2310.01798),
[Sumers et al., CoALA](https://arxiv.org/abs/2309.02427),
[Anthropic memory tool](https://platform.claude.com/docs/en/agents-and-tools/tool-use/memory-tool),
[LangGraph memory](https://docs.langchain.com/oss/python/concepts/memory),
[OpenAI Agents SDK sessions](https://openai.github.io/openai-agents-python/sessions/).

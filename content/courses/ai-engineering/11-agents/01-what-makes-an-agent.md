# What makes an agent

"Agent" is one of the most stretched words in AI engineering, so in an
interview, say which meaning you are using. The published views fall into
four groups.

## Four views

- **Anything that acts.** Classic AI textbooks, such as Russell and Norvig's
  *Artificial Intelligence: A Modern Approach*, call an agent anything that
  perceives its environment and acts on it. By that test a thermostat
  qualifies, so the word alone says little. Hugging Face's Agents Course
  narrows it to systems that use an AI model to interact with their
  environment toward a user's goal.
- **Autonomy.** OpenAI's guide describes agents as systems that carry out
  tasks for you independently, and excludes apps whose model doesn't control
  the workflow, such as simple chatbots. Google Cloud's overview ranks
  agents above assistants, which leave decisions to the user, and bots,
  which follow fixed rules.
- **Who controls the path.** Anthropic calls all of these "agentic
  systems", then separates workflows, where code fixes the order of the
  model and tool calls, from agents, where the model directs its own
  process and tool use. LangChain frames it as a scale: the more of the
  control flow the model decides, the more agentic the system.
- **The mechanism.** In 2025 Simon Willison argued that AI engineers may
  finally have settled on a short definition: an LLM agent runs tools in a
  loop to achieve a goal.

Even "workflow" shifts: in OpenAI's guide it is the task an agent carries
out, and in Anthropic's a system whose steps are fixed in code. This
course uses the second meaning.

The views share a core: a model with a goal, tools that read or change
something outside the model, results fed back to the model, and a loop that
runs until the goal is met or something stops it. They differ on whether a
fixed pipeline counts, and on how much independence earns the name.

## A spectrum, not a switch

From least to most control in the model's hands:

1. One model call, such as labelling a ticket.
2. A fixed chain of calls in an order you wrote (topic 6, Open models and
   frameworks).
3. A router: the model picks a branch, and code runs it.
4. A tool loop: the model picks every step and decides when it is done.
5. Several agents handing work to each other, or one running for hours
   (topic 12, Agent harnesses).

Each level is harder to predict, test and budget than the one before, so
climb only as far as the task needs (page 5).

## Where the loop came from

The loop most of today's agents run was popularised by the ReAct paper (Yao
et al., 2022). The model wrote a thought, then an action, such as
`search[entity]` or `finish[answer]` against a small Wikipedia API, read the
result, and repeated. In the authors' analysis, looking facts up made
hallucination far rarer than reasoning alone. ReAct beat chain-of-thought on
the FEVER fact-checking set but scored slightly below it on HotpotQA, and
combining ReAct with self-consistent chain-of-thought did best on both. On
two interactive benchmarks ReAct beat imitation and reinforcement learning
by 34 and 10 points of success rate.

Today's APIs carry the same idea without the text format: the model
returns structured tool calls (topic 4, Structured output and tool use),
and many reasoning models think between calls, as long as you pass their
reasoning back.

```python
# The smallest agent, in outline. Page 2 adds the limits it lacks.
def agent(model, run_tools, messages):
    while True:
        reply = model(messages)  # decide
        messages.append(reply.message)
        if not reply.tool_calls:
            return reply.text  # done
        messages += run_tools(reply.tool_calls)  # act, then observe
```

Sources: [OpenAI agents guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf),
[Google Cloud on AI agents](https://cloud.google.com/discover/what-are-ai-agents),
[Anthropic, Building effective agents](https://www.anthropic.com/engineering/building-effective-agents),
[LangChain on agents](https://www.langchain.com/blog/what-is-an-agent),
[Simon Willison on agents](https://simonwillison.net/2025/Sep/18/agents/),
[Hugging Face Agents Course](https://huggingface.co/learn/agents-course/unit1/what-are-agents),
[Yao et al., ReAct](https://arxiv.org/abs/2210.03629).

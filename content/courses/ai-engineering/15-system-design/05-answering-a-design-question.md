# Answering a design question

A design interview tests how you reason: whether you find the questions
that matter, put numbers on the answers and know where your design will
break. Here is one way to spend 45 minutes; stretch or shrink it to
fit.

## Six moves

1. **Pin down the job (5 minutes).** Say the brief back in a sentence,
   then ask about the job, the numbers and the limits (page 1). Write
   your assumptions where the interviewer can see them.
2. **Trace one request (15).** Follow one request from the user to the
   model and back: what arrives, what is fetched, what the model sees,
   what is checked before the user sees the reply. Name the pattern, say
   why simpler ones fall short, and give every component one job.
3. **Put numbers on it (5).** Tokens per call, calls per user action,
   monthly cost, the peak against a named limit, and a latency budget per
   step (pages 2 and 3). Round freely: the method matters more than the
   digits.
4. **Break it on purpose (10).** The provider goes down or rate limits
   you; the tail gets slow; the model is confidently wrong; a document
   hides an instruction; one tenant sees another's data; the bill spikes.
   For each, say how you would notice and what the system does (page 4).
5. **Show how you would know it works (5).** The evaluation set before
   launch, what you would watch after it, and how a new prompt or model
   reaches users: a small share of traffic first, then more if it holds.
6. **Close with the trade-offs (5).** What you chose against, and what
   would change your mind: "if traffic triples, the summaries move to a
   batch job".

Say numbers, not adjectives. Name the capability before any product. If
you don't know a price or a limit, say what you would assume and check:
an interviewer forgives a figure you don't know, not one you invent. The
six moves are a map, not a script: if the interviewer wants twenty
minutes on retrieval, go there.

## Practise with the design prompts

This topic comes with five design prompts, briefs with users, scale and
constraints: a support assistant, answers from a company wiki with
access control, an expense-report agent, a review-tagging pipeline and a
writing assistant for a million users. After this page, choose "Write a
design" and pick one. The app shows its checklist and creates a Markdown
file for your design, holding the brief and a heading per checklist
item.

Write about two pages, some 800 to 1,200 words:

- Between the brief and the first checklist heading, set out your
  assumptions and numbers and the request's path as a numbered list.
  Then write under each heading.
- Give every number its assumption, and every choice the alternative you
  turned down.
- Then mark each checklist item yourself: met, partly met or missing.

The menu also offers "Review my design (needs AI)", an optional step for
a file with writing in it. It needs an AI provider set up with
`practice setup` and, unless you have already agreed to send your work
to that provider, asks first. It sends the brief, the checklist and your
design, with anything that looks like a key removed, and replies with a
verdict and a reason for each checklist item, then the two or three
changes that would help most, and what the review cost. It won't write
the design for you, and it refuses designs over 20,000 characters.
Without a provider, use the checklist and a colleague's eyes.

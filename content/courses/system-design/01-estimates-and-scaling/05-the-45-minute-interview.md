# Running a 45-minute interview

A system design interview hands you a vague brief, such as "design a ticket
sale", and about 45 minutes. Nobody expects a finished system. The
interviewer watches what you ask before you draw, whether your numbers lead
to decisions, how you choose between options, and whether you can find the
weak spots in your own design. At senior level you are expected to lead the
conversation, not wait for prompts. The plan below is a default, not a
script: compress it for a shorter slot, and go where the interviewer steers
you.

```text
 0      5      10     15            25                       40     45
 ├──────┼──────┼──────┼─────────────┼────────────────────────┼──────┤
  scope  size   API    first design   hard parts and failures  wrap up
                data
```

The timeline splits the 45 minutes into blocks: 5 minutes each to scope,
size, and define the API and data, 10 for a first design, 15 for the hard
parts and failures, and 5 to wrap up.

## Block by block

1. **Scope (to minute 5).** Restate the brief in one sentence. Ask who uses
   it, the two or three things it must do, the scale, and which matters
   most: latency, consistency, availability or cost. Write down the features
   you agree on, and the ones you are leaving out.
2. **Size (to 10).** Only the estimates that decide something (page 1):
   "about 3,700 writes a second at the peak, twice as many reads, petabytes
   a year, so audio goes to an object store". Give the conclusion with each
   number.
3. **API and data (to 15).** A handful of calls with their inputs and
   outputs, then the main entities, their keys, and the reads and writes
   that will hit them hardest. How the data is read and written, more than
   what it is, picks the database (topic 2, Data).
4. **First design (to 25).** Draw the boxes and walk one write and one read
   through them, end to end. Start with one of each component, then use your
   numbers to say which one gives out first.
5. **Hard parts and failures (to 40).** Pick the two hardest parts, or take
   the interviewer's: a hot key, a burst, a double charge, a slow
   dependency. For each, offer two approaches, say when each wins, and
   choose. Then attack your own design: a server dies, a region goes dark, a
   message arrives twice. For each failure, say what alerts you and how the
   system responds.
6. **Wrap up (to 45).** Sum up the design in a few sentences, name its
   weakest point, and say what you would do with more time: monitoring, a
   second region, cost, a migration plan.

## Habits that help

- **Check in between blocks:** "That's the first design. Shall I go deeper
  on storage or on the read path?"
- **Watch the clock.** No diagram by minute 20? Stop estimating and draw.
- **Think out loud, and write as you go:** requirements, numbers and the
  diagram, where the interviewer can see them, with guesses marked as
  guesses.

Common ways to lose the room: drawing before asking anything; estimating
everything; designing for a billion users when the brief said a million;
long silences; and a design with no trade-off named, which suggests you
never questioned it.

Problem topics 5 to 16 follow this order. Each opens with a brief and
invites you to write your own design before reading the worked one. For
features built on language models, see the AI engineering course's topic 15,
System design for LLM apps; its page 5 gives more interview habits, such as
describing what a part must do before naming a product.

# Rafael Quintero-Sato

Software Engineer · rafael.qsato@example.invalid · Sacramento, CA

## Summary

Backend engineer with five years of experience in Python and Node.js. For the past year I
have led my company's first LLM feature, a support assistant that answers questions from our
help centre, and I want to keep building LLM products.

## Experience

### Software Engineer II, Lanternfish Software (2022–present)

Lanternfish makes scheduling software for 9,000 dental and physiotherapy clinics.

- Led the support assistant project: a retrieval-augmented chatbot over 1,200 help-centre
  articles, using a hosted LLM API, embeddings stored in PostgreSQL with pgvector, and a
  FastAPI service. It now answers 35% of support chats without a human.
- Built the ingestion job that splits, embeds and re-indexes articles when they change.
- Checked answer quality by reviewing 200 sampled conversations a month with the support
  lead, and fixed the most common failure, answers from outdated articles, by adding
  article dates to the retrieval filter.
- Designed and maintain the public REST API for clinic integrations, used by 60 partners.
- Moved the booking service's background jobs from cron to a queue with retries.

### Software Engineer, Vintry Market (2020–2022)

- Built Node.js and TypeScript services for an online farmers' market: orders, payouts and
  email notifications.
- Wrote the search endpoint on Elasticsearch, with typo tolerance and filters.
- On call for the order pipeline one week a month.

## Skills

Python, FastAPI, Node.js, TypeScript, PostgreSQL, pgvector, Redis, Elasticsearch, Docker,
AWS (Lambda, SQS, RDS), REST API design, LLM APIs, prompt design

## Education

BSc Software Engineering, Orchardgate University, 2020

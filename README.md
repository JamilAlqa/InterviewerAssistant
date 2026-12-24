# AI Interviewer

A first-round recruiter screen run by an AI, built by a recruiter on a Data & AI hiring team.

## Summary

**The problem.** A recruiter's first call with a candidate is mostly the same questions: what do you
do now, what do you want next, what pay do you expect, have you done X. Then the recruiter has to
decide which of many open roles the person fits. This project lets a candidate open a link, upload a
resume, and have that conversation with an AI. The recruiter gets the candidate ranked against
every open role, and every claim comes with the candidate's own words as evidence.

**How matching works: two layers, on purpose.**

1. *Embeddings steer the conversation.* Job requirements, resume sections and each answer are
   turned into vectors. After every answer, the interviewer measures how close the candidate is
   to each role (for each must-have, the closest piece of the candidate's text, averaged by role)
   and asks about the closest roles next.
2. *Evidence decides the score.* When the interview ends, a model judges each requirement as
   met, contradicted or unknown. The code rejects any "met" or "contradicted" that does not quote
   the resume or transcript word for word. Score = 2 × met − 3 × contradicted + 1 × nice-to-have.
   The AI never rejects anyone; a recruiter sees every result.

**Why two layers: the embedding evaluation.** I built a labelled set of 60 candidate lines against
24 requirements from six roles ([evals/embedding_set.yaml](evals/embedding_set.yaml)), including
lines that only look like a match: denials ("I've never used Airflow") and people who use the words
without doing the work (a recruiter who hired Terraform engineers).

| Metric | Word-overlap baseline | bge-small | bge-large (used by the app) |
|---|---|---|---|
| AUC: matching pair scores above non-matching pair | 0.77 | 0.88 | **0.94** |
| Closest requirement is right, rephrased lines | 25% | 67% | **79%** |
| AUC: real match vs look-alike | 0.48 | 0.48 | 0.54 |
| Look-alikes that fool it | 67% | 72% | 78% |

A real embedding model understands rephrasing ("chased down pods stuck in crash loops" →
Kubernetes) far better than word overlap, and the larger model better still. None can tell a real
match from a look-alike: all are near coin-flip level, and the larger model is fooled slightly more
often, since it is better at recognising the topic. Embeddings measure what a sentence is *about*, not whether it is *true*. So they
only steer the conversation, and scoring requires quoted evidence. Rank-based metrics are used
because each model puts its cosines on its own scale. For example, bge-small rates unrelated text at
about 0.58 and bge-large at about 0.52.

The app uses **bge-large**: an open model that runs inside the app, about 28 ms per answer on a
laptop, with 1,024 numbers per text. Amazon Titan was the first choice, but Bedrock access was
declined for this new AWS account; Titan stays available as a setting.

**Results so far.**

- Seven invented candidates, each played by a second model, were interviewed against six invented
  roles. For each candidate written to fit a role, that role ranked first in every run, sometimes
  tied on points.
- No candidate was credited with a requirement their sheet says they lack, on the requirements the
  sheets check.
- An interview plus scoring costs about 1 to 4 cents with Claude Haiku.
- 1,394 automated tests run offline, with no model calls.

**What is not proven yet.** No real candidate has used it. The simulated interviews above were run with
the word-overlap baseline, before bge-large became the default, and have not been rerun with it. Some replies take over 10
seconds, too slow for voice. The evaluation set is small, and I labelled it myself.

**Status.** Phase 1, the text interview engine and scoring, is done. Still to come: candidate and
recruiter screens, voice (speech-to-text first) and hosting on AWS. Every design decision and its
trade-off is recorded in [docs/decisions.md](docs/decisions.md).

**Built with** Python 3.13, FastAPI, SQLAlchemy (async), Postgres with pgvector, Alembic, the
Anthropic SDK (Claude Haiku), bge-large embeddings through fastembed (Amazon Titan optional),
pytest and Docker.

Try the evaluation (offline, free; downloads the models once, about 1.3 GB):

```bash
uv run python -m app.cli eval-embeddings --embedder word bge-small bge-large --details
```

## About this repository

There are no screens and no voice yet; the web app only answers a health check.

- What it should become, and the rules it must keep: [docs/spec.md](docs/spec.md)
- How it is built, phase by phase: [docs/plan.md](docs/plan.md)
- Rules for coding agents: [CLAUDE.md](CLAUDE.md)

## Setup

You need [uv](https://docs.astral.sh/uv/) and Docker. Run everything from the repository root.

```bash
uv sync                      # Python 3.13 and the packages
cp .env.example .env         # local settings; the defaults work as they are
docker compose up -d db      # Postgres with pgvector on port 5432
```

### Signing in to Claude

Only live tests and simulations call Claude. Either of these works:

1. `ant auth login` (recommended). It opens a browser and signs you in to the Claude Console, a
   separate account from claude.ai; usage is billed to that organization. The SDK finds the sign-in
   by itself, and there is no key to store. Install the command with
   `brew install anthropics/tap/ant`. If Claude Code later says that its own login has ended, run
   `/login` there first, or it may switch to this sign-in and bill your Console organization.
2. `export ANTHROPIC_API_KEY=...` in your shell. A key set this way is used instead of the sign-in.

A key in `.env` reaches only the Docker container. The commands below do not see it there.

## Tests

```bash
uv run pytest -W error       # offline: no model calls, no cost
uv run ruff check .
```

The tests need the database from the setup. They create the database `interviewer_test` and rebuild
its tables on every run, so run one test session at a time. They never use `interviewer`.

Live tests call paid services and are skipped by default. All of them together cost roughly $0.25
(an estimate from earlier runs); most of that is the seven simulated interviews.

```bash
uv run pytest -m live tests/live/test_llm_live.py    # one file, less than a cent
uv run pytest -m live                                # all; the Titan test also needs Bedrock access
```

## Simulated interviews

```bash
uv run python -m app.cli simulate forward_deployed   # one persona
uv run python -m app.cli simulate --all              # all seven
```

A second model plays a candidate from a sheet in `tests/personas/`. The command prints the
transcript, the matches with their quotes, a comparison with the sheet, and the cost: about $0.03
for one persona, $0.15 to $0.20 for all. It works in a temporary database that it deletes
afterwards. Reports and a cost ledger are kept in `.superpowers/simulations/`, which git ignores.
The command stops once the ledger reaches $1.00 in total over all runs; `--budget 2` raises that.

## The app in Docker

```bash
docker compose up -d --build                         # database and app
curl http://127.0.0.1:8000/healthz
uv run alembic upgrade head                          # create the tables in `interviewer`
docker compose down                                  # stop; the data stays
```

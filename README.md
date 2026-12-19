# AI Interviewer

A recruiter screen run by an AI. It reads job descriptions into role cards, parses a resume,
interviews the candidate in text, and then scores the finished transcript against every open role.
Each claim in a match quotes the resume or the transcript. The AI never rejects anyone: a recruiter
sees every result.

What works today is the interview engine (phase 1). There are no screens and no voice yet; the web
app only answers a health check.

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
uv run pytest -m live                                # all; the Titan test also needs AWS access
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

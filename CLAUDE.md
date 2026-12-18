# AI Interviewer: rules for coding agents

Candidate-first hiring platform: a candidate uploads a resume and does a voice screening with an AI interviewer; a recruiter dashboard shows every screening with quoted evidence.

- Spec: `docs/spec.md`. Plan: `docs/plan.md` (read both before starting a task).
- Read the `claude-api` skill before writing model code. Use the `frontend-design` skill for web work.

## Global Constraints

- Every match claim quotes the resume or the transcript and points to where. No quote, no credit. Enforced in code (Task 1.8), not only in a prompt.
- Work authorization is a flag from the candidate's own statement. Never inferred, never part of a score.
- Score per role: 2 per must-have met, −3 per must-have contradicted, +1 per nice-to-have shown.
- The AI never rejects. Every finished interview produces matches the recruiter can see.
- The interviewer does not score. Scoring is a separate model call on the finished transcript.
- No questions on age, family, health, religion or other protected topics. Pay expectations only, never current or past salary. No pronouns for candidates in generated notes.
- The transcript is append-only: one row per turn with speaker and time, never edited or summarized in place.
- Client names never reach a candidate-facing response unless the role is marked public.
- Desktop browsers only for the first version (minimum width 1024 px).
- Audio is deleted after 30 days; transcripts are kept.
- Models: `claude-haiku-5-5` for every model call. A step up to `claude-sonnet-5-5` is allowed only for the scoring pass and only if Task 1.9 shows Haiku misjudging. Model names come from config, never hard-coded in call sites.
- Every model call and every voice session records its usage, so cost per interview is stored.
- Never automate LinkedIn.

## Commands

- `uv sync` install dependencies (Python 3.13, pinned in `.python-version`). If it cannot write to `~/.local`, set `UV_PYTHON_INSTALL_DIR="$HOME/Library/Application Support/uv/python"`
- `uv run pytest` run tests (live tests are skipped). Needs the Postgres `db` service running (`docker compose up -d db`); tests use the `interviewer_test` database, created and migrated automatically
- `uv run ruff check .` lint
- `docker compose up -d --build` run Postgres (pgvector) and the app; health check at `http://127.0.0.1:8000/healthz`
- `uv run alembic upgrade head` apply database migrations to the dev database (`uv run alembic downgrade base` undoes them)
- `docker compose down` stop (keeps the database volume)

## Live tests

Tests marked `@pytest.mark.live` call paid APIs. They are deselected by default. Run them only when the task says so: `uv run pytest -m live`.

## Config

Settings come from `app/config.py` (env or `.env`; see `.env.example`). Never commit `.env` or secrets.

# InterviewerAssistant

An AI interviewer that runs first-round voice screening interviews for tech roles.

1. The recruiter picks a **role template** (e.g. Senior Backend Engineer) and enters the candidate's name.
2. The app creates a **private interview link** to send to the candidate.
3. The candidate opens the link and has a **voice conversation** with an AI interviewer (Claude), which asks one question at a time and adapts follow-up questions to their answers.
4. The full **transcript** is saved and visible to the recruiter.

## Stack

- Next.js 16 (App Router) + TypeScript, one app for UI and API
- Claude API via `@anthropic-ai/sdk`, model `claude-opus-5-5` at low effort for fast turns
- SQLite via Node's built-in `node:sqlite` (no ORM), file at `data/interviewer.db`
- Voice in the browser: Web Speech API for speech-to-text, `speechSynthesis` for text-to-speech. No extra services or keys. Works best in Chrome, Edge and Safari; Firefox candidates type their answers.

## Run it locally

Requires Node.js 22.13 or newer.

```bash
npm install
cp .env.example .env.local   # then set ANTHROPIC_API_KEY
npm run dev
```

Open http://localhost:3000 for the recruiter side. Candidate links look like `/interview/<token>`.

Set `ADMIN_PASSWORD` in `.env.local` to put the recruiter pages behind HTTP basic auth (any username). Candidate links stay public.

## Code map

| Path | What it is |
|---|---|
| `lib/db.ts` | SQLite schema and all data access (roles, interviews, messages) |
| `lib/types.ts` | Shared types |
| `lib/role-templates.ts` | Role templates seeded into an empty database |
| `lib/interviewer.ts` | Claude prompt and call that produces the interviewer's next turn |
| `lib/session.ts` | Interview flow: start, submit answer, finish |
| `app/page.tsx`, `app/roles/` | Recruiter pages: create interview links, manage role templates |
| `app/admin/interviews/[id]` | Transcript view |
| `app/interview/[token]/` | Candidate interview room (voice capture and playback) |
| `app/api/session/[token]/` | Candidate API: state, start, turn |
| `proxy.ts` | Optional basic auth for recruiter pages |

## Data model

- `roles(id, title, description, criteria JSON [{name, description}], created_at)`
- `interviews(id, role_id, token, candidate_name, candidate_email, status pending|in_progress|completed, created_at, started_at, completed_at)`
- `messages(id, interview_id, seq, speaker interviewer|candidate, text, created_at)`

# InterviewerAssistant

An AI interviewer that runs first-round voice screening interviews for tech roles.

1. The recruiter pastes a **job description** on the Jobs page. Claude reads it and extracts what the interview should assess. The app gives one **shareable job link** (`/apply/<token>`). Role templates and per-candidate links still work too.
2. Each candidate opens the link, enters their name and email, and **uploads their resume** (PDF, DOCX or text).
3. The candidate has a **voice-only conversation** with an AI interviewer (Claude). Questions are tailored to their resume and the job, with follow-ups when answers are vague. A sound wave shows who is speaking; "See transcription" shows the text of both sides.
4. When the interview ends, Claude writes a **scorecard**: a 1 to 5 score per criterion with evidence linked to the transcript, an overall recommendation, strengths, concerns and follow-up questions for the next round.
5. The recruiter reviews candidates on the **dashboard** (filter by role, sort by score), reads the scorecard, resume and full transcript, and marks each one Advance, On hold or Reject with private notes.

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
| `lib/evaluator.ts` | Claude prompt and call that scores a finished transcript against the role's criteria |
| `lib/scorecards.ts` | Runs scoring in the background after an interview completes (also backfills and retries) |
| `lib/jobs.ts` | Turns a pasted job description into a role with criteria (Claude) |
| `lib/resume.ts` | Resume upload: text extraction (unpdf, mammoth) and storage in `data/resumes/` |
| `app/page.tsx` | Recruiter dashboard: candidates by decision, role filter, score sort |
| `app/new/` | Create a one-off interview link for a named candidate |
| `app/jobs/` | Recruiter: create jobs from descriptions, copy job links |
| `app/roles/` | Manage role templates |
| `app/admin/interviews/[id]` | Candidate detail: scorecard, decision and notes, resume, full transcript |
| `app/apply/[token]/` | Candidate: name, email and resume for a job link |
| `app/interview/[token]/` | Candidate interview room (voice, waveform, transcription toggle) |
| `app/api/session/[token]/` | Candidate API: state, start, turn |
| `proxy.ts` | Optional basic auth for recruiter pages |

## Data model

- `roles(id, title, description, criteria JSON [{name, description}], job_description, company, share_token, created_at)`
- `interviews(id, role_id, token, candidate_name, candidate_email, status pending|in_progress|completed, created_at, started_at, completed_at, resume_text, resume_filename)`
- `messages(id, interview_id, seq, speaker interviewer|candidate, text, created_at)`
- `evaluations(interview_id, status generating|ready|failed, recommendation strong_yes|yes|maybe|no|insufficient, overall_score, summary, criteria JSON [{name, score 1-5|null, evidence, refs}], strengths, concerns, follow_ups, error, model, created_at, updated_at)`
- `reviews(interview_id, decision advance|hold|reject, notes, updated_at)`: the recruiter's own decision, kept apart from the AI scorecard

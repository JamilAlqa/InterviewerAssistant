# Candidate-first hiring platform — project description

**Date:** 2026-12-18 · **Status:** draft 2, accepted by the owner on 2026-12-18 as the starting point; technical build plan in `docs/superpowers/plans/2026-12-18-candidate-hiring-platform.md` · **Working title:** none yet

Lines marked *(my call)* are Claude's proposals, not decisions the owner made. Everything else is what the owner said.

## 1. Intent

Most hiring platforms start from a job and filter people out. This one starts from the person. A candidate signs in, uploads a resume, and talks to an AI voice interviewer that screens the way the owner (a recruiter on a Data & AI team, US hiring) screens by phone. The interview ends with the best-fitting role from the owner's set of open roles. The owner sees every screened candidate in a dashboard, with the reasons for each match, and then brings in the human part: their own call and the hiring manager.

Why: the owner can only phone so many people. This lets them reach far more candidates, and it gets qualified people to the role that suits them instead of the one they happened to apply to.

## 2. Goals, non-goals, anti-goals

**Goals**
- A candidate finishes a voice screening in 15–20 minutes and leaves knowing their best match and what happens next.
- For the candidate it is as easy as joining a call, and it looks clean, inviting and current.
- The owner can decide whether to call a candidate from one page in about two minutes.
- Every interview leaves a complete transcript. The owner called transcripts a very important part of capturing these conversations, and it is one reason for starting with speech to text.
- Built to grow from the start: more candidates, more roles, later more recruiters, without a rewrite.
- Cheap to run, hosted on AWS, with the cost of every interview measured.

**Non-goals for the first version**
- Hiring-manager logins, applicant-tracking integrations, automated outreach, video, mobile apps, payments.
- More than one recruiter account (but every table carries an owner id so it can be added) *(my call)*.
- Any automation of LinkedIn. Never.

**Anti-goals** (failure even if it works)
- The AI rejects someone. It only recommends; every finished interview reaches the owner.
- The AI credits a skill the candidate never showed.
- It feels like a job board or a black-box test.
- Client names or confidential role details leak to candidates.

## 3. Who uses it

- **Candidate:** signs up, consents, uploads a resume, does the voice interview, sees their result.
- **Recruiter (the owner):** manages roles, reviews candidates, moves them through stages.

## 4. Candidate experience

1. **Open the link**, from an invite the owner sends or from the public page. No password and no sign-up form *(my call)*.
2. **Upload a resume** (PDF or Word). The platform reads name, email and history from it. Anything missing or unclear is asked in the conversation, not in a form *(my call)*. A link back to their result is emailed to them.
3. **One "ready" screen:** in plain sentences, this is an AI interviewer, the conversation is transcribed and stored, a human recruiter reviews everything, and how to delete your data. A microphone check and one start button sit on the same screen *(my call)*.
4. **Voice interview**, in three parts that mirror the owner's phone screen:
   - **Opening, same for everyone:** current role and work, what they want next, pay expectations (never current or past salary), location and work model, availability, and work authorization asked directly.
   - **Narrowing:** the interviewer tracks which open roles are still in play and asks the question that best separates them. Example: client-facing experience separates forward-deployed roles from platform and staff engineering roles.
   - **Depth:** for the top one to three roles, it asks for concrete evidence of each must-have.
   - **Close:** it plays back what it heard, the candidate corrects it, and it explains next steps.
5. **Result page:** a plain summary of their profile and their top one to three matches with reasons. If nothing fits, they stay in the pool and hear when a role does *(my call)*. Roles appear as general descriptions; the client's name stays hidden unless the owner marks a role public *(my call)*.

The candidate can type instead of speaking at any point *(my call)*.

### How it should look and feel

The owner's bar: when a candidate talks to the owner today, all they do is join a call, and the owner handles the logistics. The platform must be that easy, and it must look inviting and current, on par with today's AI tools. The owner sees this as a condition of adoption, equal to being technically sound.

- The candidate does three things: open the link, upload a resume, start talking. The platform handles everything else.
- One thing per screen and one main button per screen *(my call)*.
- The interview screen is calm and mostly empty: one visual presence that shows listening, thinking and speaking, live captions, a hint of how much time is left, and controls to pause or type instead *(my call)*.
- Visual style: generous space, one typeface, one accent color, gentle motion, light and dark versions *(my call)*.
- Built for desktop browsers. The owner's decision: people do much of their job search on a desktop, and it feels more serious there. Phone layouts are not part of the first version.
- Usable by everyone: captions always on, keyboard access, readable contrast *(my call)*.
- Nothing may look like an application form.
- The look is agreed before the candidate site is built: mockups of the candidate screens and a small set of shared colors, type and components, approved by the owner. Building agents use a front-end design skill and check each screen in a browser against the approved mockups.

## 5. Recruiter dashboard

- **Roles:** paste a job description, the AI drafts criteria, the owner confirms. Same format already used in `roles/*/criteria.md`: title and variants, seniority, location, three to five must-haves with how to recognize each, nice-to-haves, exclusions, work authorization, plus a pay range *(my call)*. Roles can be opened and closed.
- **Candidates:** a list by stage (signed up, resume in, interview started, interview done, reviewed, recruiter call, sent to manager), filterable by matched role.
- **Candidate page:** resume, transcript with audio, profile, and a table per role showing each must-have as met, unknown or contradicted with the candidate's own words quoted beside it. Also pay fit, location fit, flags, a "verify on call" list, the owner's notes and stage.
- **Role page:** candidates ranked for that role.
- **Invite links:** a link to send a candidate, optionally with a role in mind. The interview still considers every open role.

## 5a. Understanding the roles

The owner's direction, to be detailed together soon: the platform should understand the jobs as well as it understands the candidates. Each job description is ingested, its qualifications and requirements are pulled out, and the result is stored in vector form, so that as candidates come in the platform can tell which roles each one is trending toward.

Proposed shape *(my calls, for that later conversation)*:
- **Ingestion:** a small Claude model reads a job description into the structured criteria of section 5, which the owner confirms. Each requirement, and the role as a whole, is also stored as a vector.
- **Candidates the same way:** the resume, and then each interview answer, are stored as vectors alongside the structured profile.
- **Trending:** closeness between a candidate and each role is recomputed after the resume and after every answer. The interviewer uses it to choose which roles to carry forward and probe. The dashboard shows it as a line per role across the interview.
- **Direction, not verdict:** vectors say where a candidate is heading and which roles to shortlist. Credit for a must-have still needs a quote (section 6).
- **Storage:** vectors live in the same Postgres database. Claude models do not produce vectors, so a separate embedding model is needed; pick one available on AWS and verify the choice.

## 6. Rules the system must keep

- Every match claim quotes the resume or the transcript and points to where. No quote, no credit.
- Work authorization is a flag from the candidate's own statement. It is never inferred from names, schools, languages or countries and never changes a score.
- No questions on age, family, health, religion or other protected topics; no pronoun guessing in notes.
- The interviewer does not score. A separate pass scores the finished transcript, so a candidate cannot talk the interviewer into a rating.
- Score per role keeps today's formula: 2 per must-have met, −3 per must-have contradicted, +1 per nice-to-have shown.
- The transcript is the record of the interview: every turn stored with speaker and time, as transcribed, never rewritten or summarized in place. Summaries and scores are separate and point back to it. The owner can search transcripts and export one as a document, to add to the transcript database they already use *(search and export are my call)*.
- When the move to speech to speech happens, it must still produce this same transcript.
- Candidates can ask for deletion. Transcripts are kept; audio is deleted after 30 days *(my call)*.
- The first release is an internal beta run by the owner, so legal review is not a concern for now (owner's decision). The consent wording on the ready screen stays, since it costs nothing *(my call)*. A legal check on AI-in-hiring and call-recording rules comes before opening beyond the beta *(my call)*.

## 7. Approaches considered

| | Approach | Trade-off |
|---|---|---|
| A | One speech-to-speech model listens, thinks and talks | Most natural. Highest cost per minute, least control over what is asked, hardest to audit. |
| **B** | **Speech to text, a text interview engine, then text to speech** | **A second or two of lag per turn. Cheap, every word logged, each part swappable.** |
| C | Typed chat only | Cheapest. Not a voice interviewer. |

**Chosen: B**, the owner's decision: start with speech to text, move to speech to speech later. To keep that later move simple, the interview's state (roles in play, topics covered, what to ask next) lives in the text engine, outside the voice layer, so a speech-to-speech model can later call the engine instead of replacing it.

## 8. How it is built *(all my calls unless noted)*

- **AWS hosting** is the owner's decision. Shape: one stateless app container, a Postgres database, file storage for resumes and audio. Runs the same way on a laptop (Docker Compose) and on AWS.
- **Backend in Python** is the owner's decision; it also reuses the tested role and scoring tools in `tools/`. Web front end in React with TypeScript.
- **Models:** minimal but effective, to be iterated on (owner's decision). A small Claude model does job-description ingestion (owner's decision) and the live interview turns. The scoring pass starts on the same small model and moves to a stronger one only if the phase 1 tests show it misjudges. The role list and instructions are cached between turns, which is the main cost lever. Builders must check current model names, prices and caching rules before coding, not rely on memory.
- **Speech:** speech-to-text and text-to-speech sit behind one small interface each. Default to AWS's own services to keep one bill; compare price and accuracy before committing.
- **Cost tracking:** every interview records tokens and audio minutes, so cost per interview is a number on the dashboard.
- **Growth:** ten roles fit in the interviewer's instructions. Beyond that, the role vectors (section 5a) shortlist the roles worth carrying into each interview.

**Data kept:** vectors for roles and candidates, candidates, consents, resumes, interviews, turns (speaker, text, audio, time), roles, criteria, matches (candidate × role, verdict and quote per criterion), notes, stage history.

## 9. Build phases

Each phase ends in something testable. Phases 2 and 3 can run side by side once 1 is done.

| # | Phase | Done when |
|---|---|---|
| 0 | Project setup: new repo in the `AIInterviewer` folder, instructions and skills for the building agents, local run, tests | A fresh agent can clone, run and test it from the instructions alone |
| 1 | Interview engine in text, no screens: job description ingestion into criteria and vectors, opening, narrowing, depth, scoring pass | Scripted fake candidates land on the expected roles, with quoted evidence |
| 1b | Look and feel: mockups of the candidate screens, shared colors, type and components. Can run alongside 1 | The owner approves the look |
| 2 | Candidate site in typed mode, built to the approved look: link, resume, ready screen, chat, result page | A person can complete a screening end to end by typing, in a desktop browser |
| 3 | Recruiter dashboard: roles, candidate list, candidate page, role page, invite links | The owner can add a role and review a finished screening |
| 4 | Voice: microphone, live transcription, spoken replies, typing fallback | The same screening works by voice |
| 5 | AWS: infrastructure as code, secrets, domain, logs, cost tracking | Live on a URL, cost per interview visible |
| 6 | Hardening: rate limits, deletion, consistency checks across similar candidates, legal check | Ready to open beyond the internal beta |

## 10. Left to the builder

Choice of speech vendors, the AWS container service, sign-in library, resume parser, turn-taking (silence detection or tap to talk), page layouts, and table details.

## 11. Open questions for the owner

1. Is this the owner's independent platform or the employer's, and may the employer's open roles be listed on it? Until answered: treated as independent, client names hidden. Not blocking for the internal beta.
2. Does the candidate see their match right away (assumed here), or only after the owner reviews it?
3. A name for the product.

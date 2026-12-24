# Decisions made while building the interview engine

Every decision taken during Phases 0 and 1 without asking the owner, in order, as written in the work log. Anything here can be changed. Where a later decision replaces an earlier one, it says so.

"Cost if wrong" is what it takes to undo. Task numbers refer to docs/plan.md.

## Decisions

- R1: InterviewEngine stays free of the database; app/interview/service.py `run_turn(interview_id, text, db, llm, embedder) -> Turn` loads, runs and saves — keeps the engine testable — cost if wrong: small refactor.
- R2: turns trigger blocks UPDATE always and DELETE unless the transaction has `SET LOCAL app.allow_turn_delete = 'on'` — spec requires candidate deletion — cost if wrong: one migration.
- R3: model-facing schemas use `list[Fact]` (key, value) and convert to dict in code; InterviewState.facts stays a dict — strict schemas forbid free keys — cost if wrong: none.
- R4: matches table gets needs_review boolean — cost if wrong: none.
- R5: app listens on 8000, Postgres on 5432 locally; both free on this Mac.
- R6: 0.1 and 0.2 get one combined review (both small, setup only); 0.2 also fixes the pytest-asyncio loop-scope warning and pins the uv image — saves a review seat — cost if wrong: none.
- R7: 1.2 and 1.3 go to one implementer and one review (two small provider clients of the same shape) — cost if wrong: none.
- R8: fix round 1 for 1.2 starts after the 1.4+1.6 implementer finishes (it uses app/llm live; one writer at a time) — cost if wrong: a few minutes.
- R9: keep the formatting as its own commit instead of discarding — nothing lost, reversible with git revert — cost if wrong: a noisy diff. signals.py is no longer byte-identical to DeliveryConsultant, code is identical.
- R10: partial names count. Scrub name variants in code, then a normalized check; a leftover goes through the existing retry, then is replaced. Pay range kept only if its figures appear in the job text (minor 1, same round). Fix starts after the 1.2 fix finishes.
- R11: Task 1.5 also owns saving a resume (row, profile, stage, chunk vectors) because 1.7 needs candidate chunks after the resume and no task named that code — cost if wrong: one small function moves.
- R12 (1.7 interfaces): the engine takes role views with requirement vectors, candidate chunk vectors and history, since section 4's constructor cannot compute trend without them; greeting is fixed text (guarantees the AI disclosure, free); narrowing moves to depth at 3 roles or 8 narrowing turns; close ends after one candidate reply. Cost if wrong: constants and one constructor.
- R13: run_turn locks the interview row with FOR NO KEY UPDATE. FOR UPDATE would deadlock with the llm_calls foreign key insert in its own transaction.
- R14: on the scanned-PDF path, an email the model read from the image is kept if it looks like an address; there is no text to check it against. Cost if wrong: a misread address, so the interviewer or the candidate should confirm it.
- C1 the 20 minutes must count active time, not wall clock (plan risk 1: an interview resumes after a drop). Ruling R15: each exchange adds at most 3 minutes. Cost if wrong: one constant.
- C2 start_interview returns the candidate's interview already in progress instead of creating a second. Ruling R16.
- C3 reply scrub must not hit a single ordinary leading word ("First, ..." for First Republic). The model never sees the hidden name, so the reply scrub uses the full core name or at least two leading words. Ruling R17.
- C4 after 3 model failures in a row, close politely instead of looping generic lines up to turn 30. Ruling R18.
- R19 (I3): sentences of a reply that contain a hidden name are dropped, never substituted; if the question goes with them, a neutral question is used. The prompt treats every company guess the same way. Cost if wrong: an occasional plainer reply.
- R20 (I2): interview model calls get a 20 s overall deadline, embeddings 5 s, row lock wait 3 s with a clear "still working on your last answer" error.
- R21 (1.7): at the narrowing limit, the cut to three roles happens after the latest answer's ruled-out roles are removed, so a role that answer excludes cannot take a better one's place. Goes in fix round 2 with whatever the re-review finds. Cost if wrong: the first depth question may touch a role that is then dropped.
- R22 (1.7): code, not only the prompt, keeps family, health and similar topics out of stored facts, with a shared check that 1.8 reuses for summaries. Round 2.
- R23 (1.7): the opening ends after 12 answers at most, and work authorization and pay are asked early enough to fit; topics still open stay marked unanswered for "verify on call" in 1.8. Cost if wrong: one constant.
- Rulings for 1.8: R24 transcript quotes count only from candidate turns; a bare yes or no is not evidence; a quote touching a protected topic is refused. R25 signals.work_auth was written for resumes and misreads spoken answers (checked), so 1.8 adds a conversational reading on top; conflicts give unknown plus verify on call. R26 scanned resumes have no text, so quotes are checked against the parsed profile and the match says to verify. R27 a failed or refused role call gives a needs_review row ranked last; all failing gives scoring_status failed. R28 matches use scrubbed role cards, since the result page shows them to candidates.
- R29 (1.7): round 3 starts after 1.8 finishes (one implementer at a time) and touches only protected.py and its tests. mentions_protected matches on a copy with contractions expanded. Industry phrases such as "race and ethnicity data" stay whole. "my salary is 170k" and "I'm at 170k" count as current pay; "my salary expectation is 170k" does not. Cost if wrong: a fact is lost, and the transcript still has it.
- R30: protected.py is a net under the prompts, not a guarantee. After round 3, further odd wordings go to the final review list, not more rounds.
- Controller findings for its fix round: S1 a killed process leaves scoring_status running forever. Ruling R31: add interviews.scoring_started_at (migration); a claim older than 10 minutes can be taken over. S2 Ruling R32: store the exact source slice as the quote, since the spec promises the candidate's own words.
- R33: 1.7 round 3 goes to a fresh sonnet builder, since the original carries 360k tokens and the fix is one pure module. Cost if wrong: one more round.
- R34: summaries are built in code from the verified verdicts (which must-haves are met, contradicted, not shown). The model no longer writes one. This removes unverified claims, verdict language, pronouns and the second call at once. Cost if wrong: plainer wording; a written summary can return in Phase 3 if the owner wants it.
- R35: the work authorization flag is set only by a short list of clear first-person present statements; anything else is unknown plus a verify line that shows where to look. A conflict or unclear answer clears an earlier flag; a question never reached leaves it.
- R36: pay accepts one amount, or two joined as a range; anything else is unknown. A wrong "within" is worse than an unknown.
- R37: a transcript quote needs real content (not only function words, auxiliaries or agreement) and at least three words, unless it contains a distinctive term from the requirement; a negation before it in the same clause downgrades met to unknown.
- R38 (1.9): if AWS is still not set up, persona runs use the deterministic word-based embedder from the interview live test. Matches do not depend on it, only the trend and the cut to three roles do. Rerun with Titan once AWS works. Cost if wrong: trend quality stays unproven until then, and must be reported that way.
- R39: recognition keywords are hints, so any keyword containing the first distinctive word of a hidden client name, in any case, is dropped before it reaches either model (interviewer and scorer). Cost if wrong: one lost hint. Round 2.
- R40: replaces R25, R35, R36, R37. Language is read by the model, and code checks the result.
- R41: round 2 goes to a fresh opus builder, because the approach changes and the escalation is warranted early.
- R42: "same as what I'm getting, which is one forty" counts as a 140 expectation: the candidate says they want that amount. Accepted, case relabelled as ambiguous, not tuned on.
- R43: if the check call fails, scoring is failed and can simply be run again, with no matches stored, instead of done with needs_review. Goes with the re-review's findings.
- R44: work authorization evidence is always "Stated in answer N", never the words. No pattern list can cover speech-to-text spellings, and the transcript has the words. Cost if wrong: one click for the recruiter.
- R45: a contradiction needs the candidate to deny the activity itself. A smaller part in one job is unknown. Tested on fresh wordings.
- R46: 1.8 round 3 and the interviewer changes from 1.9 go to one fresh opus builder in two commits, since both are prompt plus small code changes judged by the same persona runs.
- R47 (interviewer): a single request such as "Walk me through..." counts as one question. In the opening, drops never leave fewer than three roles; drops on the final turn are ignored. Depth is at most 10 answers; a must-have the candidate cannot speak to is closed after one try. A role whose main work the candidate has ruled out gets no more questions. Most replies go straight to the question. location_work_model needs both a place and a setup.
- R48: the interviewer stores only that work authorization was answered, never what. Code misread 27 of 65 answers, up to the opposite. The scoring pass is the only reader of it. Same lesson as R40.
- R49: a must-have-based drop needs a quote from the latest answer; the closest role cannot be dropped by one answer alone; a role can return after a correction.
- R50: the interviewer's spoken line is checked for protected topics in code.
- R51: a second try takes over only the reply; facts and drops of the first draft stay; both calls share one 20 second budget.
- R52: whether the work authorization question was answered is a required closed choice by the model each turn, not a pattern. Code only checks that it was asked and caps it at two asks; then the recruiter gets the open line. Third time that word patterns failed at meaning (R40, R48).
- R53: a drop names what the words deny (place, setup, or a must-have label). Closest role: only place, setup or its main must-have, never while more of its must-haves are shown than denied.
- R54: depth ends when the closest role is fully asked and no other role in play has an open must-have; a role other than the closest is not asked about after two denied must-haves or its main one. Not "closest role done" alone, because the spec wants evidence on one to three roles.
- R55: pacing is decided in code. After a question about another role, the next turn goes back to the candidate's own work. Tested by the reviewer: 8 of 8 with this note, 0 of 6 with a prompt sentence. Cost if wrong: fewer unknowns settled for second-choice roles, shown to the recruiter as "Confirm".
- R56: a turn never ends in an error from our own code; it falls back like a model error, with the traceback logged.
- R57: ready_to_close after four depth answers with the closest role fully asked may end depth (existing behavior, now the rule).
- R58: style tuning on simulated candidates ends after this round unless the review finds something Important. The players know only their sheet, so "I can't recall one" is partly an artifact. Real pilot conversations are the next useful data.
- R59: own-work answers from narrowing count toward the minimum of four depth answers. The minimum exists against thin interviews; with the closest role fully told it only adds filler.
- R60: round 4 goes to a fresh sonnet builder, not a more capable model: the reviewer supplied exact wording and places, nobody is stuck. Cost if wrong: one more round.
- R61: final review runs on opus, not Fable, because the owner wants Fable used for planning only.
- R62: one fix wave with Important 1 to 4 and the "fix now" minors; everything else waits for its phase.
- R63 (2026-12-24): the app's embedder is bge-large (BAAI/bge-large-en-v1.5), run locally with fastembed, instead of Titan. AWS declined Bedrock access for the account. On the labelled set it beat bge-small (AUC 0.94 vs 0.88; 19 vs 16 of 24 rephrased lines), gives 1,024 numbers so the database is unchanged, and takes about 28 ms per answer. Titan stays a setting (`EMBED_MODEL=amazon.titan-embed-text-v2:0`). bge-small is refused for the app (384 numbers). Persona runs default to bge-large; the word stand-in stays as a baseline. Cost if wrong: a larger server (about 1.5 to 2 GB of memory) and re-embedding if the model changes.

## Left for later

Found in reviews and put off on purpose.

- **Before Phase 2 (screens):** record which model made each stored vector, and refuse to compare vectors from different models (today the model is only a setting, so a change without re-embedding would mix them silently); a separate small connection pool for the usage log; turn numbers, a read-only current line and an ownership check in the API; restart of stuck scoring, and scoring of abandoned interviews; candidate-facing match text; the invite hint kept apart from what the candidate said; a resume length limit and parsing off the event loop; confirmation of a spoken email address; lone surrogate characters in answers and resumes; unhandled errors logged only through `without_messages`; a clear alert for billing, sign-in and rate-limit errors.
- **Before Phase 3 (recruiter side):** a lock and a unique constraint on role requirements; evidence that survives role edits; client name required or an explicit none; the resume a quote came from; cost totals per interview; job descriptions that say "we do not sponsor"; input checks for client names; must-haves tracked by card position.
- **Before Phase 4 (voice):** one lock order in `start_interview` and `run_turn` (a deadlock was shown); trend math off the event loop; embedding time inside the reply budget; shorter replies.
- **Phase 5 (AWS):** container user, Titan timeouts, a shared limit on API calls, the same pgvector version locally and on RDS, debug logging of the Anthropic and AWS libraries kept off, the bge-large model built into the container image (no download at start), its memory in the server size, a rerun of the test candidates with bge-large.
- **Phase 6:** further odd wordings of protected topics.
- **After pilot calls:** more wordings of questions about current pay, "Thanks" at the start of replies, pay asked twice, contradictions from questions for roles that do not fit, variation in credit between scoring runs, blank model replies, two questions in one.
- **Open for the owner:** whether nice-to-haves count when no must-have is met.
- **Dropped:** database host comparison, TypeError wording, PDF sniffing, a stray period after a removed client name.

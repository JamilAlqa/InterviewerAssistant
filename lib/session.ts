import "server-only";
import { appendMessage, getInterviewByToken, getRole, getTranscript, markCompleted, markStarted } from "./db";
import { ResumeError, saveResume } from "./resume";
import { MAX_CANDIDATE_ANSWERS, nextInterviewerTurn } from "./interviewer";
import { scheduleEvaluation } from "./scorecards";
import type { InterviewStatus, Speaker } from "./types";

export type SessionState = {
  candidateName: string;
  roleTitle: string;
  company: string | null;
  hasResume: boolean;
  status: InterviewStatus;
  transcript: { speaker: Speaker; text: string }[];
};

export class SessionError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

function load(token: string) {
  const interview = getInterviewByToken(token);
  if (!interview) throw new SessionError("Interview not found", 404);
  const role = getRole(interview.role_id);
  if (!role) throw new SessionError("Role not found", 404);
  return { interview, role };
}

export function getSessionState(token: string): SessionState {
  const { interview, role } = load(token);
  // Re-read status after any writes.
  const fresh = getInterviewByToken(token)!;
  return {
    candidateName: interview.candidate_name,
    roleTitle: role.title,
    company: role.company,
    hasResume: Boolean(fresh.resume_text),
    status: fresh.status,
    transcript: getTranscript(interview.id).map((m) => ({ speaker: m.speaker, text: m.text })),
  };
}

// Per-interview lock so double clicks or two tabs can't generate two turns at once.
const busy = new Set<string>();

async function withLock<T>(id: string, fn: () => Promise<T>): Promise<T> {
  if (busy.has(id)) throw new SessionError("The interviewer is still responding", 409);
  busy.add(id);
  try {
    return await fn();
  } finally {
    busy.delete(id);
  }
}

/** Starts (or resumes) the interview. Generates the opening question if there is none yet. */
export async function startSession(token: string): Promise<SessionState> {
  const { interview, role } = load(token);
  if (interview.status === "completed") return getSessionState(token);
  if (!interview.resume_text && interview.status === "pending") throw new SessionError("Please upload your resume first", 409);
  await withLock(interview.id, async () => {
    markStarted(interview.id);
    const transcript = getTranscript(interview.id);
    const last = transcript[transcript.length - 1];
    // Generate a turn when there is none yet, or when the last reply failed after a candidate answer.
    if (!last || last.speaker === "candidate") {
      const turn = await nextInterviewerTurn(role, interview, transcript);
      appendMessage(interview.id, "interviewer", turn.say);
      if (turn.done) markCompleted(interview.id);
    }
  });
  scheduleEvaluation(interview.id);
  return getSessionState(token);
}

/** Records the candidate's answer and generates the interviewer's next turn. */
export async function submitAnswer(token: string, rawText: string): Promise<SessionState> {
  const text = rawText.trim().slice(0, 8000);
  if (!text) throw new SessionError("Answer is empty", 400);
  const { interview, role } = load(token);
  if (interview.status === "completed") throw new SessionError("This interview has already finished", 409);
  if (interview.status === "pending") throw new SessionError("Interview has not started", 409);

  await withLock(interview.id, async () => {
    const before = getTranscript(interview.id);
    const last = before[before.length - 1];
    // Only accept an answer right after an interviewer turn (avoids duplicates on retry).
    if (!last || last.speaker !== "interviewer") throw new SessionError("Waiting for the interviewer", 409);
    appendMessage(interview.id, "candidate", text);

    const transcript = getTranscript(interview.id);
    const answers = transcript.filter((m) => m.speaker === "candidate").length;
    const turn = await nextInterviewerTurn(role, interview, transcript);
    appendMessage(interview.id, "interviewer", turn.say);
    if (turn.done || answers >= MAX_CANDIDATE_ANSWERS) markCompleted(interview.id);
  });
  // Score the interview in the background once it has finished.
  scheduleEvaluation(interview.id);
  return getSessionState(token);
}

/** Attaches the candidate's resume before the interview starts. */
export async function attachResume(token: string, file: File): Promise<SessionState> {
  const { interview } = load(token);
  if (interview.status !== "pending") throw new SessionError("The interview has already started", 409);
  try {
    await saveResume(interview.id, file);
  } catch (e) {
    if (e instanceof ResumeError) throw new SessionError(e.message, 400);
    throw e;
  }
  return getSessionState(token);
}

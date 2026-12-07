import "server-only";
import { after } from "next/server";
import { getEvaluation, getInterview, getRole, getTranscript, markEvaluationFailed, markEvaluationGenerating, saveEvaluation } from "./db";
import { EVALUATION_MODEL, generateScorecard } from "./evaluator";

// A "generating" row older than this is treated as abandoned (e.g. the server restarted mid-run).
const STALE_MS = 5 * 60 * 1000;

const running = new Set<string>();

/** Generates (or regenerates) the scorecard for a completed interview. Safe to call repeatedly. */
export async function runEvaluation(interviewId: string): Promise<void> {
  if (running.has(interviewId)) return;
  const interview = getInterview(interviewId);
  if (!interview || interview.status !== "completed") return;
  const role = getRole(interview.role_id);
  if (!role) return;

  running.add(interviewId);
  markEvaluationGenerating(interviewId);
  try {
    const result = await generateScorecard(role, interview, getTranscript(interviewId));
    saveEvaluation(interviewId, { ...result, model: EVALUATION_MODEL });
  } catch (err) {
    console.error(`Scorecard for interview ${interviewId} failed:`, err);
    markEvaluationFailed(interviewId, err instanceof Error ? err.message : String(err));
  } finally {
    running.delete(interviewId);
  }
}

/** True when a completed interview has no usable scorecard and none is being made. */
export function needsEvaluation(interviewId: string): boolean {
  const e = getEvaluation(interviewId);
  if (!e) return true;
  if (e.status === "generating") return !running.has(interviewId) && Date.now() - Date.parse(e.updated_at) > STALE_MS;
  return false;
}

/**
 * Runs the scorecard after the current response has been sent, so neither the candidate
 * nor the recruiter waits for it. Call from a route handler, server action or server component.
 */
export function scheduleEvaluation(interviewId: string, opts: { force?: boolean } = {}) {
  if (!opts.force && !needsEvaluation(interviewId)) return;
  if (getInterview(interviewId)?.status !== "completed") return;
  // Show "generating" right away, before the background work starts.
  markEvaluationGenerating(interviewId);
  after(() => runEvaluation(interviewId));
}

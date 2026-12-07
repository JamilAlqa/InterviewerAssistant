export type Criterion = { name: string; description: string };

export type Role = {
  id: string;
  title: string;
  description: string;
  criteria: Criterion[];
  created_at: string;
};

export type InterviewStatus = "pending" | "in_progress" | "completed";

export type Interview = {
  id: string;
  role_id: string;
  token: string;
  candidate_name: string;
  candidate_email: string | null;
  status: InterviewStatus;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
};

export type Speaker = "interviewer" | "candidate";

export type TranscriptMessage = {
  id: number;
  interview_id: string;
  seq: number;
  speaker: Speaker;
  text: string;
  created_at: string;
};

// ---------- Scorecards (recruiter dashboard) ----------

export type Recommendation = "strong_yes" | "yes" | "maybe" | "no" | "insufficient";

export type CriterionScore = {
  name: string;
  /** 1 to 5, or null when the interview didn't give enough evidence. */
  score: number | null;
  evidence: string;
  /** Transcript message numbers (messages.seq) the evidence comes from. */
  refs: number[];
};

export type EvaluationStatus = "generating" | "ready" | "failed";

export type Evaluation = {
  interview_id: string;
  status: EvaluationStatus;
  recommendation: Recommendation | null;
  /** Average of the scored criteria, 1 to 5. Null when nothing could be scored. */
  overall_score: number | null;
  summary: string;
  criteria: CriterionScore[];
  strengths: string[];
  concerns: string[];
  follow_ups: string[];
  error: string | null;
  model: string | null;
  created_at: string;
  updated_at: string;
};

export type Decision = "advance" | "hold" | "reject";

export type Review = {
  interview_id: string;
  decision: Decision | null;
  notes: string;
  updated_at: string;
};

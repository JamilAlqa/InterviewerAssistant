export type Criterion = { name: string; description: string };

export type Role = {
  id: string;
  title: string;
  description: string;
  criteria: Criterion[];
  /** Full pasted job description, for roles created from one. */
  job_description: string | null;
  company: string | null;
  /** Token for the job's shareable link /apply/[share_token]. */
  share_token: string | null;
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
  /** Plain text extracted from the candidate's uploaded resume. */
  resume_text: string | null;
  resume_filename: string | null;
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

"use server";

import { revalidatePath } from "next/cache";
import { getInterview, saveReview } from "@/lib/db";
import { scheduleEvaluation } from "@/lib/scorecards";
import type { Decision } from "@/lib/types";

const DECISIONS: Decision[] = ["advance", "hold", "reject"];

export async function saveReviewAction(formData: FormData) {
  const id = String(formData.get("interviewId") || "");
  if (!getInterview(id)) return;
  const raw = String(formData.get("decision") || "");
  const decision = (DECISIONS as string[]).includes(raw) ? (raw as Decision) : null;
  const notes = String(formData.get("notes") || "").slice(0, 5000);
  saveReview(id, { decision, notes });
  revalidatePath("/");
  revalidatePath(`/admin/interviews/${id}`);
}

export async function regenerateScorecardAction(formData: FormData) {
  const id = String(formData.get("interviewId") || "");
  if (getInterview(id)?.status !== "completed") return;
  scheduleEvaluation(id, { force: true });
  revalidatePath("/");
  revalidatePath(`/admin/interviews/${id}`);
}

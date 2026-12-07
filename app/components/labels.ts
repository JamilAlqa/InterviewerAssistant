import type { Decision, Recommendation } from "@/lib/types";

export const RECOMMENDATION_LABEL: Record<Recommendation, string> = {
  strong_yes: "Strong yes",
  yes: "Yes",
  maybe: "Maybe",
  no: "No",
  insufficient: "Not enough info",
};

export const DECISION_LABEL: Record<Decision, string> = {
  advance: "Advance",
  hold: "On hold",
  reject: "Reject",
};

export function formatDate(iso: string | null) {
  return iso ? new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "";
}

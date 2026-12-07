"use server";

import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { createInterview, createRole, getRole } from "@/lib/db";
import type { Criterion } from "@/lib/types";

export async function createInterviewAction(formData: FormData) {
  const roleId = String(formData.get("roleId") || "");
  const candidateName = String(formData.get("candidateName") || "").trim();
  const candidateEmail = String(formData.get("candidateEmail") || "").trim();
  if (!getRole(roleId) || !candidateName) redirect("/new?error=missing");
  const interview = createInterview({ roleId, candidateName, candidateEmail: candidateEmail || null });
  revalidatePath("/");
  redirect(`/new?created=${interview.id}`);
}

// Criteria are entered one per line as "Name: what good looks like".
function parseCriteria(raw: string): Criterion[] {
  return raw
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .map((l) => {
      const i = l.indexOf(":");
      return i > 0 ? { name: l.slice(0, i).trim(), description: l.slice(i + 1).trim() } : { name: l, description: "" };
    });
}

export async function createRoleAction(formData: FormData) {
  const title = String(formData.get("title") || "").trim();
  const description = String(formData.get("description") || "").trim();
  const criteria = parseCriteria(String(formData.get("criteria") || ""));
  if (!title || criteria.length === 0) redirect("/roles?error=missing");
  createRole({ title, description, criteria });
  revalidatePath("/roles");
  revalidatePath("/");
  redirect("/roles?created=1");
}

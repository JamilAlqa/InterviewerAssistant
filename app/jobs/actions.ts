"use server";

import { redirect } from "next/navigation";
import { revalidatePath } from "next/cache";
import { createJobFromDescription } from "@/lib/jobs";

export async function createJobAction(formData: FormData) {
  const jobDescription = String(formData.get("jobDescription") || "").trim();
  const title = String(formData.get("title") || "").trim();
  const company = String(formData.get("company") || "").trim();
  if (jobDescription.length < 50) redirect("/jobs?error=short");
  let roleId: string;
  try {
    roleId = (await createJobFromDescription({ jobDescription, title, company })).id;
  } catch (e) {
    console.error(e);
    redirect("/jobs?error=ai");
  }
  revalidatePath("/jobs");
  redirect(`/jobs?created=${roleId}#job-${roleId}`);
}

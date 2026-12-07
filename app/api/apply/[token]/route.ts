import { NextResponse } from "next/server";
import { createInterview, getRoleByShareToken } from "@/lib/db";
import { attachResume, SessionError } from "@/lib/session";

// Candidate applies through a job's shareable link: creates their own interview with their resume.
export async function POST(req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  const role = getRoleByShareToken(token);
  if (!role) return NextResponse.json({ error: "This job link is not valid." }, { status: 404 });

  const form = await req.formData().catch(() => null);
  const name = String(form?.get("name") ?? "").trim().slice(0, 200);
  const email = String(form?.get("email") ?? "").trim().slice(0, 200);
  const file = form?.get("resume");
  if (!name) return NextResponse.json({ error: "Please enter your name." }, { status: 400 });
  if (!(file instanceof File) || file.size === 0) return NextResponse.json({ error: "Please upload your resume." }, { status: 400 });

  const interview = createInterview({ roleId: role.id, candidateName: name, candidateEmail: email || null });
  try {
    await attachResume(interview.token, file);
  } catch (e) {
    if (e instanceof SessionError) return NextResponse.json({ error: e.message }, { status: e.status });
    console.error(e);
    return NextResponse.json({ error: "Upload failed. Please try again." }, { status: 500 });
  }
  return NextResponse.json({ interviewToken: interview.token });
}

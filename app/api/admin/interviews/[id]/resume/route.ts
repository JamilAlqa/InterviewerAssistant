import { getInterview } from "@/lib/db";
import { readResumeFile } from "@/lib/resume";

// Recruiter-only (covered by proxy.ts basic auth when ADMIN_PASSWORD is set).
export async function GET(_req: Request, ctx: { params: Promise<{ id: string }> }) {
  const { id } = await ctx.params;
  const interview = getInterview(id);
  if (!interview?.resume_filename) return new Response("Not found", { status: 404 });
  const file = readResumeFile(interview.id, interview.resume_filename);
  if (!file) return new Response("Not found", { status: 404 });
  return new Response(new Uint8Array(file.data), {
    headers: {
      "content-type": file.contentType,
      "content-disposition": `inline; filename="${interview.resume_filename.replace(/[^\w.\- ]/g, "_")}"`,
    },
  });
}

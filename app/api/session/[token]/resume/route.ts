import { NextResponse } from "next/server";
import { attachResume, SessionError } from "@/lib/session";

export async function POST(req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  const form = await req.formData().catch(() => null);
  const file = form?.get("resume");
  if (!(file instanceof File) || file.size === 0) return NextResponse.json({ error: "Please choose a resume file." }, { status: 400 });
  try {
    return NextResponse.json(await attachResume(token, file));
  } catch (e) {
    if (e instanceof SessionError) return NextResponse.json({ error: e.message }, { status: e.status });
    console.error(e);
    return NextResponse.json({ error: "Upload failed. Please try again." }, { status: 500 });
  }
}

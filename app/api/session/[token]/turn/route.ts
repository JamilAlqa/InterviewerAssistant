import { NextResponse } from "next/server";
import { SessionError, submitAnswer } from "@/lib/session";

export async function POST(req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  const body = (await req.json().catch(() => ({}))) as { text?: unknown };
  try {
    return NextResponse.json(await submitAnswer(token, typeof body.text === "string" ? body.text : ""));
  } catch (e) {
    if (e instanceof SessionError) return NextResponse.json({ error: e.message }, { status: e.status });
    console.error(e);
    return NextResponse.json({ error: "The interviewer could not respond. Please try again." }, { status: 502 });
  }
}

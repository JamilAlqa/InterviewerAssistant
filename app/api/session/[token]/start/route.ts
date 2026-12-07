import { NextResponse } from "next/server";
import { SessionError, startSession } from "@/lib/session";

export async function POST(_req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  try {
    return NextResponse.json(await startSession(token));
  } catch (e) {
    if (e instanceof SessionError) return NextResponse.json({ error: e.message }, { status: e.status });
    console.error(e);
    return NextResponse.json({ error: "The interviewer could not respond. Please try again." }, { status: 502 });
  }
}

import { NextResponse } from "next/server";
import { getSessionState, SessionError } from "@/lib/session";

export async function GET(_req: Request, ctx: { params: Promise<{ token: string }> }) {
  const { token } = await ctx.params;
  try {
    return NextResponse.json(getSessionState(token));
  } catch (e) {
    if (e instanceof SessionError) return NextResponse.json({ error: e.message }, { status: e.status });
    throw e;
  }
}

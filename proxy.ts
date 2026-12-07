import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

// Optional HTTP basic auth for the recruiter side. Candidate links (/interview/*, /apply/* and their APIs) stay public.
export function proxy(request: NextRequest) {
  const password = process.env.ADMIN_PASSWORD;
  if (!password) return NextResponse.next();

  const header = request.headers.get("authorization") || "";
  if (header.startsWith("Basic ")) {
    const decoded = atob(header.slice(6));
    const supplied = decoded.slice(decoded.indexOf(":") + 1);
    if (supplied === password) return NextResponse.next();
  }
  return new NextResponse("Authentication required", {
    status: 401,
    headers: { "WWW-Authenticate": 'Basic realm="Interviewer Assistant"' },
  });
}

export const config = {
  matcher: ["/((?!interview/|apply/|api/session/|api/apply/|_next/|favicon.ico).*)"],
};

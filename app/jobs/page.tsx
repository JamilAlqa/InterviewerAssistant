import { ensureShareToken, listRoles } from "@/lib/db";
import CopyLink from "../CopyLink";
import RecruiterNav from "../RecruiterNav";
import { createJobAction } from "./actions";
import SubmitButton from "./SubmitButton";

export const dynamic = "force-dynamic";

const ERRORS: Record<string, string> = {
  short: "Please paste the full job description.",
  ai: "Claude couldn't process that job description. Check your API key and credits, then try again.",
};

export default async function JobsPage({ searchParams }: { searchParams: Promise<{ created?: string; error?: string }> }) {
  const { created, error } = await searchParams;
  // Job-description roles first, newest first; templates after.
  const roles = listRoles().sort(
    (a, b) => Number(Boolean(b.job_description)) - Number(Boolean(a.job_description)) || b.created_at.localeCompare(a.created_at),
  );

  return (
    <>
      <RecruiterNav />
      <main className="container">
        <h1>Jobs</h1>
        <p className="muted">
          Paste a job description to get one interview link for the job. Each candidate who opens it enters their name, uploads their
          resume, and gets an interview tailored to their resume and this job.
        </p>

        <section className="card">
          <h2>New job from a job description</h2>
          {error && <p className="error">{ERRORS[error] ?? "Something went wrong."}</p>}
          <form action={createJobAction}>
            <div className="grid2">
              <div>
                <label htmlFor="company">Company or client (optional)</label>
                <input id="company" name="company" placeholder="PwC" />
              </div>
              <div>
                <label htmlFor="title">Job title (optional, read from the description if empty)</label>
                <input id="title" name="title" placeholder="Google Cloud Platform Engineer" />
              </div>
            </div>
            <label htmlFor="jobDescription">Job description</label>
            <textarea id="jobDescription" name="jobDescription" required minLength={50} style={{ minHeight: 220 }} placeholder="Paste the full job description here…" />
            <p style={{ marginTop: 16 }}>
              <SubmitButton pending="Reading the job description…">Create job link</SubmitButton>
            </p>
          </form>
        </section>

        {roles.map((r) => {
          const shareToken = ensureShareToken(r.id);
          return (
            <section className={`card${created === r.id ? " notice" : ""}`} key={r.id} id={`job-${r.id}`}>
              {created === r.id && <p><strong>Your job link is ready. Send it to candidates.</strong></p>}
              <h2>
                {r.title}
                {r.company && <span className="muted"> · {r.company}</span>}
                {!r.job_description && <span className="badge" style={{ marginLeft: 8 }}>template</span>}
              </h2>
              <p>{r.description}</p>
              <CopyLink path={`/apply/${shareToken}`} />
              <details style={{ marginTop: 12 }}>
                <summary className="small">What the interviewer will assess ({r.criteria.length})</summary>
                <ul>
                  {r.criteria.map((c) => (
                    <li key={c.name}><strong>{c.name}</strong>{c.description && `: ${c.description}`}</li>
                  ))}
                </ul>
                {r.job_description && (
                  <details>
                    <summary className="small">Full job description</summary>
                    <p className="small" style={{ whiteSpace: "pre-wrap" }}>{r.job_description}</p>
                  </details>
                )}
              </details>
            </section>
          );
        })}
      </main>
    </>
  );
}

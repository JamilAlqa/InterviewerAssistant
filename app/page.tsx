import Link from "next/link";
import { getInterview, listInterviews, listRoles } from "@/lib/db";
import { createInterviewAction } from "./actions";
import CopyLink from "./CopyLink";
import RecruiterNav from "./RecruiterNav";

export const dynamic = "force-dynamic";

export default async function Home({ searchParams }: { searchParams: Promise<{ created?: string; error?: string }> }) {
  const { created, error } = await searchParams;
  const roles = listRoles();
  const interviews = listInterviews();
  const createdInterview = created ? getInterview(created) : null;

  return (
    <>
      <RecruiterNav />
      <main className="container">
        <h1>Interviews</h1>

        {createdInterview && (
          <div className="card notice">
            <strong>Interview link for {createdInterview.candidate_name} is ready.</strong>
            <p className="small">Send this link to the candidate. It works once they open it in Chrome, Edge or Safari with a microphone.</p>
            <CopyLink path={`/interview/${createdInterview.token}`} />
          </div>
        )}

        <section className="card">
          <h2>New interview</h2>
          {error && <p className="error">Please pick a role and enter the candidate&apos;s name.</p>}
          <form action={createInterviewAction}>
            <label htmlFor="roleId">Role template</label>
            <select id="roleId" name="roleId" required defaultValue="">
              <option value="" disabled>Choose a role…</option>
              {roles.map((r) => (
                <option key={r.id} value={r.id}>{r.title}</option>
              ))}
            </select>
            <div className="grid2">
              <div>
                <label htmlFor="candidateName">Candidate name</label>
                <input id="candidateName" name="candidateName" required placeholder="Jane Doe" />
              </div>
              <div>
                <label htmlFor="candidateEmail">Candidate email (optional)</label>
                <input id="candidateEmail" name="candidateEmail" type="email" placeholder="jane@example.com" />
              </div>
            </div>
            <p className="row" style={{ marginTop: 16 }}>
              <button type="submit">Create interview link</button>
              <Link href="/roles" className="small">Manage role templates</Link>
            </p>
          </form>
        </section>

        <section className="card">
          <h2>All interviews</h2>
          {interviews.length === 0 ? (
            <p className="muted">No interviews yet.</p>
          ) : (
            <table>
              <thead>
                <tr><th>Candidate</th><th>Role</th><th>Status</th><th>Created</th><th></th></tr>
              </thead>
              <tbody>
                {interviews.map((i) => (
                  <tr key={i.id}>
                    <td>{i.candidate_name}{i.candidate_email && <div className="small muted">{i.candidate_email}</div>}</td>
                    <td>{i.role_title}</td>
                    <td><span className={`badge ${i.status}`}>{i.status.replace("_", " ")}</span></td>
                    <td className="small">{new Date(i.created_at).toLocaleString()}</td>
                    <td><Link href={`/admin/interviews/${i.id}`}>{i.message_count > 0 ? "Transcript" : "Details"}</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </main>
    </>
  );
}

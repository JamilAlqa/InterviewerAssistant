import Link from "next/link";
import { listDashboard, listRoles, type DashboardRow } from "@/lib/db";
import { scheduleEvaluation } from "@/lib/scorecards";
import AutoRefresh from "./components/AutoRefresh";
import ScoreBar from "./components/ScoreBar";
import { DECISION_LABEL, RECOMMENDATION_LABEL, formatDate } from "./components/labels";
import RecruiterNav from "./RecruiterNav";

export const dynamic = "force-dynamic";

const VIEWS = {
  review: { label: "To review", empty: "Nothing waiting for review. Finished interviews without a decision show up here." },
  advance: { label: "Advancing", empty: "No candidates marked to advance yet." },
  hold: { label: "On hold", empty: "No candidates on hold." },
  reject: { label: "Rejected", empty: "No rejected candidates." },
  all_done: { label: "All finished", empty: "No finished interviews yet." },
  open: { label: "Not finished", empty: "No interviews waiting on candidates." },
} as const;
type View = keyof typeof VIEWS;

function inView(row: DashboardRow, view: View) {
  const done = row.status === "completed";
  switch (view) {
    case "review":
      return done && !row.decision;
    case "advance":
    case "hold":
    case "reject":
      return done && row.decision === view;
    case "all_done":
      return done;
    case "open":
      return !done;
  }
}

const REC_RANK = { strong_yes: 4, yes: 3, maybe: 2, no: 1, insufficient: 0 } as const;

function sortRows(rows: DashboardRow[], sort: string) {
  if (sort !== "score") return rows; // already newest first
  return [...rows].sort((a, b) => {
    const s = (b.evaluation?.overall_score ?? -1) - (a.evaluation?.overall_score ?? -1);
    if (s !== 0) return s;
    const ra = a.evaluation?.recommendation ? REC_RANK[a.evaluation.recommendation] : -1;
    const rb = b.evaluation?.recommendation ? REC_RANK[b.evaluation.recommendation] : -1;
    return rb - ra;
  });
}

function href(params: { view: string; role: string; sort: string }) {
  const q = new URLSearchParams();
  if (params.view !== "review") q.set("view", params.view);
  if (params.role) q.set("role", params.role);
  if (params.sort !== "date") q.set("sort", params.sort);
  const s = q.toString();
  return s ? `/?${s}` : "/";
}

function Scorecell({ row }: { row: DashboardRow }) {
  const e = row.evaluation;
  if (!e || e.status === "generating") return <span className="small muted">Scoring…</span>;
  if (e.status === "failed" && !e.summary) return <span className="small error">Scoring failed</span>;
  return <ScoreBar score={e.overall_score} />;
}

export default async function Dashboard({
  searchParams,
}: {
  searchParams: Promise<{ view?: string; role?: string; sort?: string }>;
}) {
  const sp = await searchParams;
  const view: View = sp.view && sp.view in VIEWS ? (sp.view as View) : "review";
  const role = sp.role || "";
  const sort = sp.sort === "score" ? "score" : "date";

  const all = listDashboard();
  // Backfill: score any finished interview that has no scorecard yet (e.g. finished before scoring existed).
  for (const row of all) if (row.status === "completed" && !row.evaluation) scheduleEvaluation(row.id);
  const generating = all.some((r) => r.status === "completed" && (!r.evaluation || r.evaluation.status === "generating"));

  const roles = listRoles();
  const byRole = role ? all.filter((r) => r.role_id === role) : all;
  const rows = sortRows(byRole.filter((r) => inView(r, view)), sort);
  const finished = view !== "open";

  return (
    <>
      <RecruiterNav />
      {generating && <AutoRefresh />}
      <main className="container wide">
        <div className="row spread">
          <h1>Candidates</h1>
          <Link href="/new" className="button">New interview</Link>
        </div>

        <nav className="tabs" aria-label="Filter by decision">
          {(Object.keys(VIEWS) as View[]).map((v) => (
            <Link key={v} href={href({ view: v, role, sort })} className={v === view ? "tab active" : "tab"}>
              {VIEWS[v].label} <span className="count">{byRole.filter((r) => inView(r, v)).length}</span>
            </Link>
          ))}
        </nav>

        <form className="filters row" action="/">
          {view !== "review" && <input type="hidden" name="view" value={view} />}
          <label htmlFor="role" className="inline">Role</label>
          <select id="role" name="role" defaultValue={role}>
            <option value="">All roles</option>
            {roles.map((r) => (
              <option key={r.id} value={r.id}>{r.title}</option>
            ))}
          </select>
          {finished && (
            <>
              <label htmlFor="sort" className="inline">Sort</label>
              <select id="sort" name="sort" defaultValue={sort}>
                <option value="date">Newest first</option>
                <option value="score">Highest score first</option>
              </select>
            </>
          )}
          <button type="submit" className="secondary">Apply</button>
        </form>

        <section className="card flush">
          {rows.length === 0 ? (
            <p className="muted pad">{VIEWS[view].empty}</p>
          ) : finished ? (
            <table>
              <thead>
                <tr>
                  <th>Candidate</th>
                  <th>Role</th>
                  <th>AI recommendation</th>
                  <th>Score</th>
                  <th>Summary</th>
                  <th>Finished</th>
                  <th>Decision</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => {
                  const e = r.evaluation;
                  return (
                    <tr key={r.id}>
                      <td>
                        <Link href={`/admin/interviews/${r.id}`} className="strong">{r.candidate_name}</Link>
                        {r.candidate_email && <div className="small muted">{r.candidate_email}</div>}
                      </td>
                      <td className="small">{r.role_title}</td>
                      <td>
                        {e?.recommendation ? (
                          <span className={`rec ${e.recommendation}`}>{RECOMMENDATION_LABEL[e.recommendation]}</span>
                        ) : (
                          <span className="small muted">—</span>
                        )}
                      </td>
                      <td><Scorecell row={r} /></td>
                      <td className="small summary-cell">{e?.summary}</td>
                      <td className="small nowrap">{formatDate(r.completed_at)}</td>
                      <td>
                        {r.decision ? (
                          <span className={`decision ${r.decision}`}>{DECISION_LABEL[r.decision]}</span>
                        ) : (
                          <Link href={`/admin/interviews/${r.id}`} className="small">Review</Link>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <table>
              <thead>
                <tr><th>Candidate</th><th>Role</th><th>Status</th><th>Answers so far</th><th>Created</th><th></th></tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id}>
                    <td>{r.candidate_name}{r.candidate_email && <div className="small muted">{r.candidate_email}</div>}</td>
                    <td className="small">{r.role_title}</td>
                    <td><span className={`badge ${r.status}`}>{r.status.replace("_", " ")}</span></td>
                    <td className="small">{r.answer_count}</td>
                    <td className="small nowrap">{formatDate(r.created_at)}</td>
                    <td><Link href={`/admin/interviews/${r.id}`} className="small">Link and details</Link></td>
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

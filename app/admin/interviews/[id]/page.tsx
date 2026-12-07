import Link from "next/link";
import { notFound } from "next/navigation";
import { getEvaluation, getInterview, getReview, getRole, getTranscript } from "@/lib/db";
import { scheduleEvaluation } from "@/lib/scorecards";
import type { Decision } from "@/lib/types";
import AutoRefresh from "../../../components/AutoRefresh";
import ScoreBar from "../../../components/ScoreBar";
import { DECISION_LABEL, RECOMMENDATION_LABEL, formatDate } from "../../../components/labels";
import CopyLink from "../../../CopyLink";
import RecruiterNav from "../../../RecruiterNav";
import { regenerateScorecardAction, saveReviewAction } from "./actions";

export const dynamic = "force-dynamic";

function minutesBetween(a: string | null, b: string | null) {
  if (!a || !b) return null;
  return Math.max(1, Math.round((Date.parse(b) - Date.parse(a)) / 60000));
}

export default async function InterviewDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const interview = getInterview(id);
  if (!interview) notFound();
  const role = getRole(interview.role_id);
  const transcript = getTranscript(interview.id);
  const done = interview.status === "completed";

  if (done) scheduleEvaluation(interview.id); // no-op when a scorecard exists or is on its way
  const evaluation = getEvaluation(interview.id);
  const review = getReview(interview.id);
  const generating = done && (!evaluation || evaluation.status === "generating");
  const hasResult = !!evaluation?.summary;
  const duration = minutesBetween(interview.started_at, interview.completed_at);
  const answers = transcript.filter((m) => m.speaker === "candidate").length;

  return (
    <>
      <RecruiterNav />
      {generating && <AutoRefresh />}
      <main className="container wide">
        <p className="small"><Link href="/">← All candidates</Link></p>

        <div className="row spread">
          <div>
            <h1 style={{ marginBottom: 4 }}>{interview.candidate_name}</h1>
            <p className="muted small" style={{ marginTop: 0 }}>
              {role?.title}
              {interview.candidate_email && <> · {interview.candidate_email}</>}
              {interview.resume_filename && (
                <>
                  {" · "}
                  <a href={`/api/admin/interviews/${interview.id}/resume`} target="_blank" rel="noreferrer">Resume</a>
                </>
              )}
              {interview.completed_at && <> · Finished {formatDate(interview.completed_at)}</>}
              {duration && <> · {duration} min</>}
              {done && <> · {answers} answers</>}
            </p>
          </div>
          {!done && <span className={`badge ${interview.status}`}>{interview.status.replace("_", " ")}</span>}
        </div>

        {!done && (
          <section className="card">
            <p style={{ marginTop: 0 }}>
              The scorecard appears here once the candidate finishes the interview.
            </p>
            <CopyLink path={`/interview/${interview.token}`} />
          </section>
        )}

        {done && (
          <div className="detail-grid">
            <div>
              <section className="card">
                <div className="row spread">
                  <h2 style={{ margin: 0 }}>AI scorecard</h2>
                  {evaluation && evaluation.status !== "generating" && (
                    <form action={regenerateScorecardAction}>
                      <input type="hidden" name="interviewId" value={interview.id} />
                      <button type="submit" className="secondary small-button">
                        {evaluation.status === "failed" ? "Try again" : "Re-score"}
                      </button>
                    </form>
                  )}
                </div>

                {generating && (
                  <p className="muted">
                    {hasResult ? "Re-scoring this interview…" : "Scoring this interview against the role's criteria. This usually takes under a minute…"}
                  </p>
                )}
                {evaluation?.status === "failed" && (
                  <p className="error small">Scoring failed: {evaluation.error}. Use Try again, and check that ANTHROPIC_API_KEY is set.</p>
                )}

                {hasResult && evaluation && (
                  <>
                    <div className="headline">
                      {evaluation.recommendation && (
                        <span className={`rec big ${evaluation.recommendation}`}>{RECOMMENDATION_LABEL[evaluation.recommendation]}</span>
                      )}
                      <div>
                        <div className="small muted">Overall</div>
                        <ScoreBar score={evaluation.overall_score} />
                      </div>
                    </div>
                    <p>{evaluation.summary}</p>

                    <table className="criteria">
                      <thead>
                        <tr><th>Criterion</th><th>Score</th><th>Evidence</th></tr>
                      </thead>
                      <tbody>
                        {evaluation.criteria.map((c) => (
                          <tr key={c.name}>
                            <td className="strong">{c.name}</td>
                            <td><ScoreBar score={c.score} label={c.name} /></td>
                            <td className="small">
                              {c.evidence}
                              {c.refs.length > 0 && (
                                <span className="refs">
                                  {" "}
                                  {c.refs.map((n) => (
                                    <a key={n} href={`#m-${n}`} className="ref">#{n}</a>
                                  ))}
                                </span>
                              )}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>

                    <div className="grid2 lists">
                      <div>
                        <h3>Strengths</h3>
                        {evaluation.strengths.length ? <ul>{evaluation.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul> : <p className="muted small">None noted.</p>}
                      </div>
                      <div>
                        <h3>Concerns</h3>
                        {evaluation.concerns.length ? <ul>{evaluation.concerns.map((s, i) => <li key={i}>{s}</li>)}</ul> : <p className="muted small">None noted.</p>}
                      </div>
                    </div>
                    {evaluation.follow_ups.length > 0 && (
                      <>
                        <h3>Ask in the next round</h3>
                        <ul>{evaluation.follow_ups.map((s, i) => <li key={i}>{s}</li>)}</ul>
                      </>
                    )}
                    <p className="small muted" style={{ marginBottom: 0 }}>
                      AI-generated from the transcript on {formatDate(evaluation.updated_at)}. Use it as a starting point and check the transcript before deciding.
                    </p>
                  </>
                )}
              </section>

              <section className="card">
                <h2>Transcript</h2>
                <div className="transcript">
                  {transcript.map((m) => (
                    <div key={m.id} id={`m-${m.seq}`} className={`bubble ${m.speaker}`}>
                      <span className="who">
                        {m.speaker === "interviewer" ? "AI interviewer" : interview.candidate_name} <span className="seq">#{m.seq}</span>
                      </span>
                      {m.text}
                    </div>
                  ))}
                </div>
              </section>
            </div>

            <aside>
              <section className="card sticky">
                <h2>Your decision</h2>
                <form action={saveReviewAction}>
                  <input type="hidden" name="interviewId" value={interview.id} />
                  <div className="decisions">
                    {(["advance", "hold", "reject"] as Decision[]).map((d) => (
                      <label key={d} className={`decision-option ${d}`}>
                        <input type="radio" name="decision" value={d} defaultChecked={review?.decision === d} />
                        {DECISION_LABEL[d]}
                      </label>
                    ))}
                  </div>
                  <label htmlFor="notes">Notes</label>
                  <textarea id="notes" name="notes" defaultValue={review?.notes ?? ""} placeholder="Private notes for yourself or the hiring team" />
                  <p className="row" style={{ marginBottom: 0 }}>
                    <button type="submit">Save</button>
                    {review && <span className="small muted">Saved {formatDate(review.updated_at)}</span>}
                  </p>
                </form>
              </section>
            </aside>
          </div>
        )}

        {!done && transcript.length > 0 && (
          <section className="card">
            <h2>Transcript so far</h2>
            <div className="transcript">
              {transcript.map((m) => (
                <div key={m.id} className={`bubble ${m.speaker}`}>
                  <span className="who">{m.speaker === "interviewer" ? "AI interviewer" : interview.candidate_name}</span>
                  {m.text}
                </div>
              ))}
            </div>
          </section>
        )}
      </main>
    </>
  );
}

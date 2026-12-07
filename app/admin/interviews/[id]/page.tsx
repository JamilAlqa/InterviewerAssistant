import Link from "next/link";
import { notFound } from "next/navigation";
import { getInterview, getRole, getTranscript } from "@/lib/db";
import CopyLink from "../../../CopyLink";
import RecruiterNav from "../../../RecruiterNav";

export const dynamic = "force-dynamic";

export default async function InterviewDetail({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const interview = getInterview(id);
  if (!interview) notFound();
  const role = getRole(interview.role_id);
  const transcript = getTranscript(interview.id);

  return (
    <>
      <RecruiterNav />
      <main className="container">
        <p className="small"><Link href="/">← All interviews</Link></p>
        <h1>{interview.candidate_name}</h1>
        <section className="card">
          <p className="row">
            <span>{role?.title}</span>
            <span className={`badge ${interview.status}`}>{interview.status.replace("_", " ")}</span>
          </p>
          <p className="small muted">
            Created {new Date(interview.created_at).toLocaleString()}
            {interview.started_at && ` · Started ${new Date(interview.started_at).toLocaleString()}`}
            {interview.completed_at && ` · Finished ${new Date(interview.completed_at).toLocaleString()}`}
          </p>
          {interview.status !== "completed" && <CopyLink path={`/interview/${interview.token}`} />}
        </section>

        <section className="card">
          <h2>Transcript</h2>
          {transcript.length === 0 ? (
            <p className="muted">The candidate hasn&apos;t started yet.</p>
          ) : (
            <div className="transcript">
              {transcript.map((m) => (
                <div key={m.id} className={`bubble ${m.speaker}`}>
                  <span className="who">{m.speaker === "interviewer" ? "AI interviewer" : interview.candidate_name}</span>
                  {m.text}
                </div>
              ))}
            </div>
          )}
        </section>
      </main>
    </>
  );
}

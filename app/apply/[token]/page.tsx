import { getRoleByShareToken } from "@/lib/db";
import ApplyForm from "./ApplyForm";

export const dynamic = "force-dynamic";
export const metadata = { title: "Screening interview" };

export default async function ApplyPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  const role = getRoleByShareToken(token);

  return (
    <div className="stage">
      {role && (
        <header className="stage-header">
          <div className="job">
            {role.title}
            {role.company && <span className="company"> · {role.company}</span>}
          </div>
          <div className="muted small">Screening interview</div>
        </header>
      )}
      <main className="stage-main">
        <div className="panel">
          {role ? (
            <>
              <div className="steps"><span className="on" /><span /></div>
              <h1>{role.title}{role.company ? ` at ${role.company}` : ""}</h1>
              <p>
                Thanks for your interest. The first step is a short voice interview with an AI interviewer, about 15 minutes. Tell us
                who you are and upload your resume so the questions fit your experience.
              </p>
              <ApplyForm token={token} />
            </>
          ) : (
            <div className="center">
              <h1>Link not found</h1>
              <p>This job link is not valid. Please check it with your recruiter.</p>
            </div>
          )}
        </div>
      </main>
    </div>
  );
}

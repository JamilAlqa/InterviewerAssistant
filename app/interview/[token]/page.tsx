import InterviewRoom from "./InterviewRoom";

export const metadata = { title: "Screening interview" };

export default async function InterviewPage({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <InterviewRoom token={token} />;
}

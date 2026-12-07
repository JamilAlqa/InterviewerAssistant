import Link from "next/link";

export default function RecruiterNav() {
  return (
    <nav className="nav">
      <Link href="/" className="brand">Interviewer Assistant</Link>
      <Link href="/">Interviews</Link>
      <Link href="/jobs">Jobs</Link>
      <Link href="/roles">Role templates</Link>
    </nav>
  );
}

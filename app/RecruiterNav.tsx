import Link from "next/link";

export default function RecruiterNav() {
  return (
    <nav className="nav">
      <Link href="/" className="brand">Interviewer Assistant</Link>
      <Link href="/">Dashboard</Link>
      <Link href="/jobs">Jobs</Link>
      <Link href="/new">New interview</Link>
      <Link href="/roles">Role templates</Link>
    </nav>
  );
}

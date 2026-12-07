"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import ResumeDropzone from "@/app/components/ResumeDropzone";

export default function ApplyForm({ token }: { token: string }) {
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function onSubmit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const form = new FormData(e.currentTarget);
    if (!file) return setError("Please upload your resume.");
    form.set("resume", file);
    setBusy(true);
    setError("");
    const res = await fetch(`/api/apply/${token}`, { method: "POST", body: form });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) {
      setBusy(false);
      return setError(data.error || "Something went wrong. Please try again.");
    }
    router.push(`/interview/${data.interviewToken}`);
  }

  return (
    <form onSubmit={onSubmit}>
      <label htmlFor="name">Full name</label>
      <input id="name" name="name" required autoComplete="name" />
      <label htmlFor="email">Email</label>
      <input id="email" name="email" type="email" required autoComplete="email" />
      <label>Resume</label>
      <ResumeDropzone file={file} onFile={setFile} />
      {error && <p className="error small">{error}</p>}
      <p className="center" style={{ marginTop: 22 }}>
        <button type="submit" disabled={busy}>{busy ? "Reading your resume…" : "Continue"}</button>
      </p>
    </form>
  );
}

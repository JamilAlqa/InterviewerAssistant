"use client";

import { useState } from "react";
import ResumeDropzone from "@/app/components/ResumeDropzone";
import type { SessionState } from "./InterviewRoom";

export default function ResumeUpload({ token, onDone }: { token: string; onDone: (s: SessionState) => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function upload() {
    if (!file) return setError("Please choose your resume first.");
    setBusy(true);
    setError("");
    const body = new FormData();
    body.append("resume", file);
    const res = await fetch(`/api/session/${token}/resume`, { method: "POST", body });
    const data = await res.json().catch(() => ({}));
    setBusy(false);
    if (!res.ok) return setError(data.error || "Upload failed. Please try again.");
    onDone(data as SessionState);
  }

  return (
    <>
      <ResumeDropzone file={file} onFile={setFile} />
      {error && <p className="error small">{error}</p>}
      <p className="center" style={{ marginTop: 20 }}>
        <button onClick={upload} disabled={busy || !file}>{busy ? "Reading your resume…" : "Continue"}</button>
      </p>
    </>
  );
}

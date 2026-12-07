"use client";

import { useState } from "react";

/** File picker with drag and drop for a resume (PDF, DOCX, TXT). */
export default function ResumeDropzone({ file, onFile }: { file: File | null; onFile: (f: File | null) => void }) {
  const [drag, setDrag] = useState(false);
  return (
    <label
      className={`dropzone${drag ? " drag" : ""}`}
      onDragOver={(e) => {
        e.preventDefault();
        setDrag(true);
      }}
      onDragLeave={() => setDrag(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDrag(false);
        onFile(e.dataTransfer.files?.[0] ?? null);
      }}
    >
      <input
        type="file"
        name="resume"
        accept=".pdf,.docx,.txt,.md,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain"
        onChange={(e) => onFile(e.target.files?.[0] ?? null)}
      />
      {file ? (
        <>
          <span className="file">{file.name}</span>
          <div className="small muted">Click to choose a different file</div>
        </>
      ) : (
        <>
          Drop your resume here or <u>browse</u>
          <div className="small muted">PDF, Word (.docx) or text, up to 5 MB</div>
        </>
      )}
    </label>
  );
}

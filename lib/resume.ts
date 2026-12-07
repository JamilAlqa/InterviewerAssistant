import "server-only";
import fs from "node:fs";
import path from "node:path";
import mammoth from "mammoth";
import { extractText, getDocumentProxy } from "unpdf";
import { setResume } from "./db";

export const MAX_RESUME_BYTES = 5 * 1024 * 1024;
const MAX_RESUME_CHARS = 30_000;
const ALLOWED = [".pdf", ".docx", ".txt", ".md"];

export class ResumeError extends Error {}

const RESUME_DIR = path.join(path.dirname(process.env.DATABASE_PATH || path.join(process.cwd(), "data", "x.db")), "resumes");

async function extract(ext: string, buf: Buffer): Promise<string> {
  if (ext === ".pdf") {
    const pdf = await getDocumentProxy(new Uint8Array(buf));
    const { text } = await extractText(pdf, { mergePages: true });
    return text;
  }
  if (ext === ".docx") return (await mammoth.extractRawText({ buffer: buf })).value;
  return buf.toString("utf8");
}

/** Validates the uploaded resume, extracts its text, stores the file and attaches it to the interview. */
export async function saveResume(interviewId: string, file: File): Promise<void> {
  const ext = path.extname(file.name).toLowerCase();
  if (!ALLOWED.includes(ext)) throw new ResumeError("Please upload your resume as a PDF, Word (.docx) or text file.");
  if (file.size > MAX_RESUME_BYTES) throw new ResumeError("That file is larger than 5 MB. Please upload a smaller version.");
  const buf = Buffer.from(await file.arrayBuffer());

  let text: string;
  try {
    text = (await extract(ext, buf)).replace(/[ \t]+/g, " ").replace(/\n{3,}/g, "\n\n").trim();
  } catch {
    throw new ResumeError("We couldn't read that file. Please try a different PDF or Word file.");
  }
  if (text.length < 100) {
    throw new ResumeError("We couldn't find text in that file (it may be a scanned image). Please upload a text-based PDF or Word file.");
  }

  fs.mkdirSync(RESUME_DIR, { recursive: true });
  for (const e of ALLOWED) fs.rmSync(path.join(RESUME_DIR, interviewId + e), { force: true });
  fs.writeFileSync(path.join(RESUME_DIR, interviewId + ext), buf);
  setResume(interviewId, file.name.slice(0, 200), text.slice(0, MAX_RESUME_CHARS));
}

export function readResumeFile(interviewId: string, filename: string): { data: Buffer; contentType: string } | null {
  const ext = path.extname(filename).toLowerCase();
  const p = path.join(RESUME_DIR, interviewId + ext);
  if (!fs.existsSync(p)) return null;
  const types: Record<string, string> = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
  };
  return { data: fs.readFileSync(p), contentType: types[ext] ?? "application/octet-stream" };
}

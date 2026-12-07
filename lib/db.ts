import "server-only";
import { DatabaseSync } from "node:sqlite";
import { randomBytes, randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { ROLE_TEMPLATES } from "./role-templates";
import type { Criterion, Interview, InterviewStatus, Role, Speaker, TranscriptMessage } from "./types";

const DB_PATH = process.env.DATABASE_PATH || path.join(process.cwd(), "data", "interviewer.db");

function open(): DatabaseSync {
  fs.mkdirSync(path.dirname(DB_PATH), { recursive: true });
  const db = new DatabaseSync(DB_PATH);
  db.exec(`
    PRAGMA journal_mode = WAL;
    PRAGMA foreign_keys = ON;

    CREATE TABLE IF NOT EXISTS roles (
      id TEXT PRIMARY KEY,
      title TEXT NOT NULL,
      description TEXT NOT NULL DEFAULT '',
      criteria TEXT NOT NULL DEFAULT '[]',
      created_at TEXT NOT NULL
    );

    CREATE TABLE IF NOT EXISTS interviews (
      id TEXT PRIMARY KEY,
      role_id TEXT NOT NULL REFERENCES roles(id),
      token TEXT NOT NULL UNIQUE,
      candidate_name TEXT NOT NULL,
      candidate_email TEXT,
      status TEXT NOT NULL DEFAULT 'pending',
      created_at TEXT NOT NULL,
      started_at TEXT,
      completed_at TEXT
    );

    CREATE TABLE IF NOT EXISTS messages (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      interview_id TEXT NOT NULL REFERENCES interviews(id) ON DELETE CASCADE,
      seq INTEGER NOT NULL,
      speaker TEXT NOT NULL,
      text TEXT NOT NULL,
      created_at TEXT NOT NULL,
      UNIQUE (interview_id, seq)
    );
  `);

  // Columns added after the first version.
  addColumn(db, "roles", "job_description", "TEXT");
  addColumn(db, "roles", "company", "TEXT");
  addColumn(db, "roles", "share_token", "TEXT");
  db.exec("CREATE UNIQUE INDEX IF NOT EXISTS roles_share_token ON roles(share_token)");
  addColumn(db, "interviews", "resume_text", "TEXT");
  addColumn(db, "interviews", "resume_filename", "TEXT");

  const count = db.prepare("SELECT COUNT(*) AS n FROM roles").get() as { n: number };
  if (count.n === 0) {
    const insert = db.prepare("INSERT INTO roles (id, title, description, criteria, created_at) VALUES (?, ?, ?, ?, ?)");
    for (const t of ROLE_TEMPLATES) {
      insert.run(randomUUID(), t.title, t.description, JSON.stringify(t.criteria), now());
    }
  }
  return db;
}

function addColumn(db: DatabaseSync, table: string, column: string, type: string) {
  const cols = db.prepare(`PRAGMA table_info(${table})`).all() as { name: string }[];
  if (!cols.some((c) => c.name === column)) db.exec(`ALTER TABLE ${table} ADD COLUMN ${column} ${type}`);
}

// Reuse one connection across hot reloads in dev.
const g = globalThis as unknown as { __interviewerDb?: DatabaseSync };
export function db(): DatabaseSync {
  if (!g.__interviewerDb) g.__interviewerDb = open();
  return g.__interviewerDb;
}

function now() {
  return new Date().toISOString();
}

type Row = Record<string, unknown>;

function toRole(r: Row): Role {
  return {
    id: String(r.id),
    title: String(r.title),
    description: String(r.description),
    criteria: JSON.parse(String(r.criteria)) as Criterion[],
    job_description: r.job_description == null ? null : String(r.job_description),
    company: r.company == null ? null : String(r.company),
    share_token: r.share_token == null ? null : String(r.share_token),
    created_at: String(r.created_at),
  };
}

function toInterview(r: Row): Interview {
  return {
    id: String(r.id),
    role_id: String(r.role_id),
    token: String(r.token),
    candidate_name: String(r.candidate_name),
    candidate_email: r.candidate_email == null ? null : String(r.candidate_email),
    status: r.status as InterviewStatus,
    created_at: String(r.created_at),
    started_at: r.started_at == null ? null : String(r.started_at),
    completed_at: r.completed_at == null ? null : String(r.completed_at),
    resume_text: r.resume_text == null ? null : String(r.resume_text),
    resume_filename: r.resume_filename == null ? null : String(r.resume_filename),
  };
}

function toMessage(r: Row): TranscriptMessage {
  return {
    id: Number(r.id),
    interview_id: String(r.interview_id),
    seq: Number(r.seq),
    speaker: r.speaker as Speaker,
    text: String(r.text),
    created_at: String(r.created_at),
  };
}

// ---------- Roles ----------

export function listRoles(): Role[] {
  return (db().prepare("SELECT * FROM roles ORDER BY created_at, title").all() as Row[]).map(toRole);
}

export function getRole(id: string): Role | null {
  const r = db().prepare("SELECT * FROM roles WHERE id = ?").get(id) as Row | undefined;
  return r ? toRole(r) : null;
}

export function createRole(input: {
  title: string;
  description: string;
  criteria: Criterion[];
  jobDescription?: string | null;
  company?: string | null;
}): Role {
  const id = randomUUID();
  db()
    .prepare(
      "INSERT INTO roles (id, title, description, criteria, job_description, company, share_token, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
    )
    .run(id, input.title, input.description, JSON.stringify(input.criteria), input.jobDescription || null, input.company || null, newToken(), now());
  return getRole(id)!;
}

function newToken() {
  return randomBytes(18).toString("base64url");
}

export function getRoleByShareToken(token: string): Role | null {
  const r = db().prepare("SELECT * FROM roles WHERE share_token = ?").get(token) as Row | undefined;
  return r ? toRole(r) : null;
}

/** Returns the role's shareable job link token, creating one for roles made before links existed. */
export function ensureShareToken(roleId: string): string {
  const role = getRole(roleId);
  if (!role) throw new Error("Role not found");
  if (role.share_token) return role.share_token;
  const token = newToken();
  db().prepare("UPDATE roles SET share_token = ? WHERE id = ?").run(token, roleId);
  return token;
}

// ---------- Interviews ----------

export function createInterview(input: { roleId: string; candidateName: string; candidateEmail?: string | null }): Interview {
  const id = randomUUID();
  const token = newToken();
  db()
    .prepare(
      "INSERT INTO interviews (id, role_id, token, candidate_name, candidate_email, status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
    )
    .run(id, input.roleId, token, input.candidateName, input.candidateEmail || null, now());
  return getInterview(id)!;
}

export type InterviewListItem = Interview & { role_title: string; message_count: number };

export function listInterviews(): InterviewListItem[] {
  const rows = db()
    .prepare(
      `SELECT i.*, r.title AS role_title,
              (SELECT COUNT(*) FROM messages m WHERE m.interview_id = i.id) AS message_count
       FROM interviews i JOIN roles r ON r.id = i.role_id
       ORDER BY i.created_at DESC`,
    )
    .all() as Row[];
  return rows.map((r) => ({ ...toInterview(r), role_title: String(r.role_title), message_count: Number(r.message_count) }));
}

export function getInterview(id: string): Interview | null {
  const r = db().prepare("SELECT * FROM interviews WHERE id = ?").get(id) as Row | undefined;
  return r ? toInterview(r) : null;
}

export function getInterviewByToken(token: string): Interview | null {
  const r = db().prepare("SELECT * FROM interviews WHERE token = ?").get(token) as Row | undefined;
  return r ? toInterview(r) : null;
}

export function markStarted(id: string) {
  db().prepare("UPDATE interviews SET status = 'in_progress', started_at = COALESCE(started_at, ?) WHERE id = ? AND status = 'pending'").run(now(), id);
}

export function markCompleted(id: string) {
  db().prepare("UPDATE interviews SET status = 'completed', completed_at = ? WHERE id = ?").run(now(), id);
}

// ---------- Transcript ----------

export function getTranscript(interviewId: string): TranscriptMessage[] {
  return (db().prepare("SELECT * FROM messages WHERE interview_id = ? ORDER BY seq").all(interviewId) as Row[]).map(toMessage);
}

export function appendMessage(interviewId: string, speaker: Speaker, text: string): TranscriptMessage {
  const d = db();
  const next = d.prepare("SELECT COALESCE(MAX(seq), 0) + 1 AS seq FROM messages WHERE interview_id = ?").get(interviewId) as { seq: number };
  const info = d
    .prepare("INSERT INTO messages (interview_id, seq, speaker, text, created_at) VALUES (?, ?, ?, ?, ?)")
    .run(interviewId, next.seq, speaker, text, now());
  return toMessage(d.prepare("SELECT * FROM messages WHERE id = ?").get(info.lastInsertRowid) as Row);
}

// ---------- Resumes ----------

export function setResume(interviewId: string, filename: string, text: string) {
  db().prepare("UPDATE interviews SET resume_filename = ?, resume_text = ? WHERE id = ?").run(filename, text, interviewId);
}

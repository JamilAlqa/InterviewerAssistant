import "server-only";
import path from "node:path";

/**
 * Root folder for everything the app writes (SQLite db, uploaded resumes).
 * Vercel's filesystem is read-only except /tmp, so use /tmp/data there.
 * Note: /tmp on Vercel is ephemeral, so data resets when the server restarts.
 * DATA_DIR overrides the default; DATABASE_PATH still overrides the db file.
 */
export const DATA_DIR =
  process.env.DATA_DIR ||
  (process.env.DATABASE_PATH
    ? path.dirname(process.env.DATABASE_PATH)
    : process.env.VERCEL
      ? "/tmp/data"
      : path.join(process.cwd(), "data"));

export const DB_PATH = process.env.DATABASE_PATH || path.join(DATA_DIR, "interviewer.db");

export const RESUME_DIR = path.join(DATA_DIR, "resumes");

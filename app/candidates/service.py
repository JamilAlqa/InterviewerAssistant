"""Saving a parsed resume: the row, the profile, the stage move and the vectors.

Functions flush but never commit; the caller owns the transaction.
"""

import uuid

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from app.candidates.schemas import CandidateProfile, Job
from app.db.models import Candidate, CandidateChunk, Resume, StageEvent
from app.embeddings.base import Embedder


def _job_chunk(job: Job) -> str:
    if not job.start:
        when = ""
    elif job.end is None:
        when = f" ({job.start} to present)"
    elif job.end:
        when = f" ({job.start} to {job.end})"
    else:
        when = f" (from {job.start})"
    head = f"{job.title} at {job.company}{when}".strip()
    return f"{head}. {job.summary}".strip() if job.summary.strip() else head


def resume_chunks(profile: CandidateProfile) -> list[str]:
    """One chunk per job, one for skills, one for headline and education; empty ones skipped."""
    chunks = [c for j in profile.jobs if (c := _job_chunk(j)).strip(" .")]
    if profile.skills:
        chunks.append("Skills: " + ", ".join(profile.skills))
    top = [profile.headline.strip()] if profile.headline and profile.headline.strip() else []
    if profile.education:
        top.append("Education: " + "; ".join(profile.education))
    if top:
        chunks.append(". ".join(top))
    return chunks


async def save_resume(
    db: AsyncSession,
    candidate_id: uuid.UUID,
    *,
    storage_key: str,
    filename: str | None,
    text: str,
    profile: CandidateProfile,
    embedder: Embedder,
) -> Resume:
    candidate = await db.get(Candidate, candidate_id)
    if candidate is None:
        raise LookupError(f"no candidate {candidate_id}")
    chunks = resume_chunks(profile)
    vectors = await embedder.embed(chunks) if chunks else []  # before any write
    resume = Resume(
        candidate_id=candidate.id, s3_key=storage_key, filename=filename, extracted_text=text
    )
    db.add(resume)
    await db.flush()
    candidate.profile = profile.model_dump()
    if not candidate.name and profile.name:
        candidate.name = profile.name
    if not candidate.email and profile.email:
        candidate.email = profile.email
    if candidate.stage == "signed_up":
        db.add(
            StageEvent(
                owner_id=candidate.owner_id,
                candidate_id=candidate.id,
                from_stage="signed_up",
                to_stage="resume_in",
            )
        )
        candidate.stage = "resume_in"
    # A new resume replaces the old one's chunks; chunks from interview turns stay.
    await db.execute(
        delete(CandidateChunk).where(
            CandidateChunk.candidate_id == candidate.id, CandidateChunk.source == "resume"
        )
    )
    db.add_all(
        CandidateChunk(
            candidate_id=candidate.id,
            source="resume",
            resume_id=resume.id,
            text=t,
            embedding=v,
        )
        for t, v in zip(chunks, vectors, strict=True)
    )
    await db.flush()
    return resume

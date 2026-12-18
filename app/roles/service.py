"""Role lifecycle: create a draft from a job description, open it (vectors), close it.

The card JSON on the role row is the source of truth; `role_requirements` rows and the vectors are
derived from it when the role opens. Functions flush but never commit; the caller owns the
transaction.
"""

import re
import uuid

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Role, RoleRequirement
from app.embeddings.base import Embedder
from app.llm.client import LLMClient
from app.roles.ingest import ingest_jd
from app.roles.schemas import Requirement, RoleCard

CLIENT_PLACEHOLDER = "the client"


def scrub_client_name(text: str, client_name: str) -> str:
    """Replace the whole phrase, any case, wherever it stands as its own words."""
    phrase = r"\s+".join(re.escape(p) for p in client_name.split())
    return re.sub(rf"(?<!\w){phrase}(?!\w)", CLIENT_PLACEHOLDER, text, flags=re.IGNORECASE)


def _scrubbed(card: RoleCard, client_name: str | None) -> RoleCard:
    if not client_name or not client_name.strip():
        return card
    return card.model_copy(
        update={
            "title": scrub_client_name(card.title, client_name),
            "title_variants": [scrub_client_name(t, client_name) for t in card.title_variants],
            "public_summary": scrub_client_name(card.public_summary, client_name),
        }
    )


async def create_role(
    db: AsyncSession,
    owner_id: uuid.UUID,
    jd_text: str,
    llm: LLMClient,
    client_name: str | None = None,
) -> Role:
    card = _scrubbed(await ingest_jd(jd_text, llm, client_name=client_name), client_name)
    role = Role(
        owner_id=owner_id,
        status="draft",
        title=card.title,
        jd_text=jd_text,
        card=card.model_dump(),
        public_summary=card.public_summary,
        client_name=client_name,
        pay_min=card.pay_min,
        pay_max=card.pay_max,
    )
    db.add(role)
    await db.flush()
    return role


async def _get(db: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await db.get(Role, role_id)
    if role is None:
        raise LookupError(f"no role {role_id}")
    return role


def _requirement_text(r: Requirement) -> str:
    return f"{r.label}: {r.description} ({', '.join(r.recognize_by)})"


def _role_text(card: RoleCard) -> str:
    musts = "; ".join(r.label for r in card.must_haves)
    return f"{card.title}. {card.public_summary} Must have: {musts}."


async def open_role(db: AsyncSession, role_id: uuid.UUID, embedder: Embedder) -> Role:
    role = await _get(db, role_id)
    if role.status == "open":
        return role
    card = RoleCard.model_validate(role.card)
    existing = await db.scalar(
        select(func.count()).select_from(RoleRequirement).where(RoleRequirement.role_id == role.id)
    )
    # A closed role keeps its rows (match evidence points at them), so reopening reuses them.
    if not existing:
        reqs = [("must", r) for r in card.must_haves] + [("nice", r) for r in card.nice_to_haves]
        vectors = await embedder.embed([_requirement_text(r) for _, r in reqs])
        db.add_all(
            RoleRequirement(
                role_id=role.id,
                kind=kind,
                label=r.label,
                description=r.description,
                keywords=r.recognize_by,
                embedding=vec,
            )
            for (kind, r), vec in zip(reqs, vectors, strict=True)
        )
    if role.embedding is None:
        (role.embedding,) = await embedder.embed([_role_text(card)])
    role.status = "open"
    await db.flush()
    return role


async def close_role(db: AsyncSession, role_id: uuid.UUID) -> Role:
    role = await _get(db, role_id)
    role.status = "closed"
    await db.flush()
    return role

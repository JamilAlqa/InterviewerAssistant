"""Role lifecycle: create a draft from a job description, open it (vectors), close it.

The card JSON on the role row is the source of truth; `role_requirements` rows and the vectors are
derived from it when the role opens. Functions flush but never commit; the caller owns the
transaction.
"""

import logging
import uuid

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Role, RoleRequirement
from app.embeddings.base import Embedder
from app.llm.client import LLMClient
from app.roles.ingest import ingest_jd
from app.roles.schemas import Requirement, RoleCard

log = logging.getLogger(__name__)


def read_card(role: Role) -> RoleCard | None:
    """The role's card, or None if it does not validate. Only the number of errors is logged: their
    text quotes the card, which can name the client."""
    try:
        return RoleCard.model_validate(role.card)
    except ValidationError as err:
        log.error("the card of role %s does not validate: %d errors", role.id, err.error_count())
        return None


async def create_role(
    db: AsyncSession,
    owner_id: uuid.UUID,
    jd_text: str,
    llm: LLMClient,
    client_name: str | None = None,
) -> Role:
    # ingest_jd guarantees the client name is absent from title, variants and public_summary.
    card = await ingest_jd(jd_text, llm, client_name=client_name)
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

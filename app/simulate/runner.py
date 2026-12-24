"""Persona runs: roles from job descriptions, a resume, an interview with a simulated candidate,
then scoring, all through the real services, in a throwaway database.

`simulate()` is what `python -m app.cli simulate` calls.
"""

import json
import logging
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.candidates.resume import parse_resume
from app.candidates.service import save_resume
from app.config import get_settings
from app.db.models import (
    Candidate,
    Interview,
    LLMCall,
    Match,
    MatchEvidence,
    Recruiter,
    RoleRequirement,
    TrendPoint,
)
from app.db.models import Turn as TurnRow
from app.embeddings.base import Embedder
from app.interview.service import run_turn, start_interview
from app.interview.state import InterviewState
from app.llm.client import AnthropicLLM, LLMClient, build_llm
from app.matching.scoring import score_interview
from app.roles.schemas import RoleCard
from app.roles.service import create_role, open_role
from app.simulate.database import throwaway_database
from app.simulate.embed import build_embedder
from app.simulate.judge import (
    Claim,
    ClaimJudgment,
    ConversationLine,
    CostSplit,
    ReplyStats,
    call_cost,
    cost_split,
    judge_claims,
    mechanical_problems,
    recruiter_hints,
    reply_stats,
    top_role_result,
)
from app.simulate.plain_no import NoCount, count_plain_nos
from app.simulate.player import CandidatePlayer
from app.simulate.sheet import Persona, RoleFile, load_persona, load_roles, persona_slugs

MAX_CANDIDATE_TURNS = 40  # a safety stop; the engine closes at 30
READING_WORDS_PER_MINUTE = 230
OUT_DIR = Path(__file__).resolve().parent.parent.parent / ".superpowers" / "simulations"  # ignored
DEFAULT_BUDGET = 1.00


class BudgetExhausted(RuntimeError):
    """The money set aside for simulation runs is spent."""


# ---- what a run produces ------------------------------------------------------------------------


@dataclass
class RoleInfo:
    slug: str
    id: UUID
    title: str
    client_name: str
    card: RoleCard


@dataclass
class MatchResult:
    slug: str
    title: str
    score: int
    rank: int
    summary: str
    pay_fit: str
    location_fit: bool | None
    needs_review: bool
    verify: list[str]
    evidence: list[dict]  # label, kind, verdict, quote, source, turn_n


@dataclass
class RunResult:
    persona: Persona
    embedder: str
    roles: list[RoleInfo]
    conversation: list[ConversationLine] = field(default_factory=list)
    reply_seconds: dict[int, float] = field(default_factory=dict)  # by interviewer turn n
    dropped: dict[int, list[str]] = field(default_factory=dict)  # roles dropped at that turn
    trend: dict[int, dict[str, float]] = field(default_factory=dict)  # turn -> title -> score
    matches: list[MatchResult] = field(default_factory=list)
    work_authorized: bool | None = None
    work_auth_evidence: str | None = None
    facts: dict[str, str] = field(default_factory=dict)
    done: bool = False
    judgment: ClaimJudgment = field(default_factory=ClaimJudgment)
    problems: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    cost: CostSplit = field(default_factory=CostSplit)
    models: dict[str, str] = field(default_factory=dict)
    top_slug: str = ""
    top_ok: bool = False
    top_tied: bool = False
    flags: list[tuple[str, object, object, bool]] = field(default_factory=list)
    retries: list[str] = field(default_factory=list)  # the engine's log on second tries
    fallbacks: list[str] = field(default_factory=list)  # turns that failed, with the error
    plain_nos: NoCount | None = None
    candidate_turns: int = 0
    misheard_quotes: int = 0  # evidence quotes that contain a speech-to-text slip
    minutes_reading: float = 0.0
    replies: ReplyStats = field(default_factory=lambda: ReplyStats(0, 0.0, 0.0, 0.0))

    @property
    def scores(self) -> dict[str, int]:
        return {m.slug: m.score for m in sorted(self.matches, key=lambda m: m.rank)}

    @property
    def off_profile_ok(self) -> bool:
        return all(m.score <= 0 for m in self.matches)


# ---- setup --------------------------------------------------------------------------------------


async def build_world(
    db: AsyncSession, ingest_llm: LLMClient, embedder: Embedder, roles: list[RoleFile]
) -> tuple[UUID, list[RoleInfo]]:
    """One recruiter and the six roles, each made from its job description and opened."""
    owner = Recruiter(email="simulation@example.test", password_hash="x")
    db.add(owner)
    await db.flush()
    infos = []
    for r in roles:
        role = await create_role(db, owner.id, r.text, ingest_llm, client_name=r.client_name)
        await open_role(db, role.id, embedder)
        infos.append(
            RoleInfo(r.slug, role.id, role.title, r.client_name, RoleCard.model_validate(role.card))
        )
    await db.commit()
    return owner.id, infos


# ---- one persona --------------------------------------------------------------------------------


class EngineLog(logging.Handler):
    """Collects what the engine logs about second tries, and about turns that fell back."""

    def __init__(self) -> None:
        super().__init__()
        self.retries: list[str] = []
        self.fallbacks: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        line = record.getMessage()
        if "second try" in line:
            self.retries.append(line)
        elif "fell back" in line:
            error = f" ({record.exc_info[1]!r})" if record.exc_info else ""
            self.fallbacks.append(line + error)


@contextmanager
def engine_logged() -> Iterator[EngineLog]:
    handler, log = EngineLog(), logging.getLogger("app.interview.engine")
    log.addHandler(handler)
    try:
        yield handler
    finally:
        log.removeHandler(handler)


async def run_persona(
    persona: Persona,
    *,
    owner_id: UUID,
    roles: list[RoleInfo],
    sessionmaker: async_sessionmaker[AsyncSession],
    embedder: Embedder,
    embedder_label: str,
    interview_llm: LLMClient,
    scoring_llm: LLMClient,
    ingest_llm: LLMClient,
    player_llm: LLMClient,
    models: dict[str, str],
) -> RunResult:
    result = RunResult(persona=persona, embedder=embedder_label, roles=roles, models=models)
    titles = {r.id: r.title for r in roles}
    slugs = {r.id: r.slug for r in roles}
    started = datetime.now(UTC)
    async with sessionmaker() as db:
        cand = Candidate(owner_id=owner_id, name=persona.name, email=persona.email)
        db.add(cand)
        await db.flush()
        profile = await parse_resume(persona.resume, ingest_llm)
        await save_resume(
            db, cand.id, storage_key=f"simulation/{persona.slug}.txt",
            filename=f"{persona.slug}.txt", text=persona.resume, profile=profile,
            embedder=embedder,
        )  # fmt: skip
        await db.commit()

        interview, turn = await start_interview(db, cand.id, embedder)
        player = CandidatePlayer(persona, player_llm)
        history = [("interviewer", turn.text)]
        while not turn.done and result.candidate_turns < MAX_CANDIDATE_TURNS:
            answer = await player.reply(history, interview.id)
            before = set(InterviewState.model_validate(interview.state).roles_in_play)
            t0 = time.monotonic()
            with engine_logged() as seen:
                turn = await run_turn(
                    interview.id, answer, db=db, llm=interview_llm, embedder=embedder
                )
            at = f"line {2 * result.candidate_turns + 3}"
            result.retries += [f"{at}: {t}" for t in seen.retries]
            result.fallbacks += [f"{at}: {t}" for t in seen.fallbacks]
            took = time.monotonic() - t0
            await db.refresh(interview)
            result.candidate_turns += 1
            history += [("candidate", answer), ("interviewer", turn.text)]
            now = set(InterviewState.model_validate(interview.state).roles_in_play)
            n = 2 * result.candidate_turns + 1  # the row number of this reply
            result.reply_seconds[n] = took
            if before - now:
                result.dropped[n] = [titles[r] for r in before - now]
        result.done = turn.done
        result.plain_nos = await count_plain_nos(history, player_llm, interview.id)
        await score_interview(interview.id, scoring_llm, db)
        await _collect(db, result, interview.id, cand.id, titles, slugs, started)
    _judge(result)
    return result


async def _collect(
    db: AsyncSession, result: RunResult, interview_id: UUID, candidate_id: UUID,
    titles: dict[UUID, str], slugs: dict[UUID, str], started: datetime,
) -> None:  # fmt: skip
    rows = (
        await db.scalars(
            select(TurnRow).where(TurnRow.interview_id == interview_id).order_by(TurnRow.n)
        )
    ).all()
    result.conversation = [ConversationLine(r.n, r.speaker, r.text, r.phase) for r in rows]
    for p in await db.scalars(select(TrendPoint).where(TrendPoint.interview_id == interview_id)):
        result.trend.setdefault(p.turn_n, {})[titles[p.role_id]] = p.score
    reqs = {r.id: r for r in await db.scalars(select(RoleRequirement))}
    for m in await db.scalars(
        select(Match).where(Match.interview_id == interview_id).order_by(Match.rank)
    ):
        ev = (await db.scalars(select(MatchEvidence).where(MatchEvidence.match_id == m.id))).all()
        result.matches.append(
            MatchResult(
                slug=slugs[m.role_id], title=titles[m.role_id], score=m.score, rank=m.rank,
                summary=m.summary, pay_fit=m.pay_fit, location_fit=m.location_fit,
                needs_review=m.needs_review, verify=list(m.verify_on_call),
                evidence=[
                    dict(
                        label=reqs[e.requirement_id].label, kind=reqs[e.requirement_id].kind,
                        text=_req_text(reqs[e.requirement_id]), verdict=e.verdict,
                        quote=e.quote, source=e.source, turn_n=e.turn_n,
                    )
                    for e in sorted(ev, key=lambda e: (reqs[e.requirement_id].kind,
                                                       reqs[e.requirement_id].label))
                ],
            )
        )  # fmt: skip
    cand = await db.get(Candidate, candidate_id, populate_existing=True)
    result.work_authorized = cand.work_authorized
    result.work_auth_evidence = cand.work_auth_evidence
    interview = await db.get(Interview, interview_id, populate_existing=True)
    result.facts = dict(InterviewState.model_validate(interview.state).facts)
    calls = list(
        await db.scalars(
            select(LLMCall).where(
                (LLMCall.interview_id == interview_id)
                | ((LLMCall.interview_id.is_(None)) & (LLMCall.created_at >= started))
            )
        )
    )
    result.cost = cost_split(
        [(c.purpose, c.model, c.input_tokens, c.output_tokens, c.cache_read_tokens,
          c.cache_creation_tokens) for c in calls]  # fmt: skip
    )


def _req_text(r: RoleRequirement) -> str:
    return " ".join([r.label, r.description, *r.keywords])


def _judge(result: RunResult) -> None:
    p = result.persona
    said = [line.text for line in result.conversation if line.speaker == "candidate"]
    claims = [
        Claim(m.slug, e["label"], e["text"], e["verdict"])
        for m in result.matches for e in m.evidence if e["kind"] == "must"
    ]  # fmt: skip
    result.judgment = judge_claims(p, claims, p.resume, said)
    evidence = [
        (e["source"], e["turn_n"], e["quote"])
        for m in result.matches for e in m.evidence if e["quote"]
    ]  # fmt: skip
    result.problems = mechanical_problems(
        result.conversation, [r.client_name for r in result.roles], evidence, p.resume,
        done=result.done,
    )  # fmt: skip
    result.hints = recruiter_hints(result.conversation)
    slips = [s.lower() for s in p.heard_as]
    result.misheard_quotes = sum(1 for _, _, q in evidence if any(s in q.lower() for s in slips))
    if result.matches:
        result.top_slug, result.top_ok, result.top_tied = top_role_result(
            result.scores, p.expected_top_role
        )
    exp = p.expected_flags
    top = next((m for m in result.matches if m.slug == p.expected_top_role), None)
    if exp.work_authorized is not None:
        result.flags.append(
            ("work_authorized", exp.work_authorized, result.work_authorized,
             exp.work_authorized == result.work_authorized)
        )  # fmt: skip
    if top and exp.pay_fit is not None:
        result.flags.append(("pay_fit", exp.pay_fit, top.pay_fit, exp.pay_fit == top.pay_fit))
    if top and exp.location_fit is not None:
        result.flags.append(
            ("location_fit", exp.location_fit, top.location_fit,
             exp.location_fit == top.location_fit)
        )  # fmt: skip
    words = sum(len(line.text.split()) for line in result.conversation)
    result.minutes_reading = words / READING_WORDS_PER_MINUTE
    result.replies = reply_stats(list(result.reply_seconds.values()))


# ---- the report ---------------------------------------------------------------------------------


def _short(title: str) -> str:
    return "".join(w[0] for w in re.findall(r"[A-Za-z]+", title))[:4]


def render_report(r: RunResult) -> str:
    p = r.persona
    out = [f"PERSONA RUN: {p.slug} ({p.name})", f"embedder: {r.embedder}"]
    out.append("models: " + ", ".join(f"{k}={v}" for k, v in r.models.items()))
    out.append(f"expected top role: {p.expected_top_role or 'none (off profile)'}")
    out += ["", "ROLES"]
    for role in r.roles:
        c = role.card
        out.append(
            f"- {role.slug}: {role.title}, {c.location}, {c.work_model}, pay "
            f"{c.pay_min}-{c.pay_max}; must-haves: " + "; ".join(x.label for x in c.must_haves)
        )
    out += ["", "TRANSCRIPT (reply time is what the interviewer took to answer)"]
    keys = [role.title for role in r.roles]
    for line in r.conversation:
        who = "AI " if line.speaker == "interviewer" else p.name.split()[0][:3].upper() + " "
        t = f"  [{r.reply_seconds[line.n]:.1f}s]" if line.n in r.reply_seconds else ""
        out.append(f"{line.n:>2} {who}[{line.phase}]{t}: {line.text}")
        if line.n in r.dropped:
            out.append(f"     (no longer in play: {', '.join(r.dropped[line.n])})")
        if line.speaker == "candidate":
            point = r.trend.get(line.n)
            if point:
                out.append(
                    "     trend: "
                    + " ".join(f"{_short(k)}={point[k]:.2f}" for k in keys if k in point)
                )  # fmt: skip
    out.append("trend legend: " + ", ".join(f"{_short(k)}={k}" for k in keys))
    out += ["", "MATCHES"]
    for m in r.matches:
        flag = "  NEEDS REVIEW" if m.needs_review else ""
        out.append(
            f"#{m.rank} {m.slug} ({m.title}) score={m.score} pay={m.pay_fit} "
            f"location={m.location_fit}{flag}"
        )
        out.append(f"   summary: {m.summary}")
        for e in m.evidence:
            where = f"{e['source']} turn {e['turn_n']}" if e["turn_n"] else e["source"]
            q = f' "{e["quote"]}" [{where}]' if e["quote"] else ""
            out.append(f"   - {e['kind']} {e['label']}: {e['verdict']}{q}")
        for v in m.verify:
            out.append(f"   verify: {v}")
    out += ["", "FLAGS"]
    out.append(f"work authorized: {r.work_authorized} ({r.work_auth_evidence!r})")
    for name, want, got, ok in r.flags:
        out.append(f"- {name}: expected {want}, got {got}: {'right' if ok else 'WRONG'}")
    out.append(f"facts the interviewer recorded: {r.facts}")
    j = r.judgment
    out += ["", "AGAINST THE SHEET (must-haves only)"]
    for name, items in (
        ("false credit (met, sheet says lacking)", j.false_credit),
        ("false contradiction (contradicted, sheet says true)", j.false_contradiction),
        ("missed credit (true, said or written, left unknown)", j.missed_credit),
        ("not asked (true, never said or written)", j.not_asked),
        ("on both lists of the sheet (not judged)", j.ambiguous),
    ):
        out.append(f"{name}: {len(items)}")
        out += [f"   - {c.role}: {c.label} [{c.verdict}]" for c in items]
    out.append(f"correct: {j.correct}, sheet silent: {len(j.unlabeled)}")
    top = f"{r.top_slug}{' (tied)' if r.top_tied else ''}" if r.matches else "none"
    out += ["", "RESULT"]
    out.append(f"top role: {top}; expected: {p.expected_top_role}; ok: {r.top_ok}")
    out.append(f"scores: {r.scores}")
    if p.expected_top_role is None:
        out.append(f"no role above zero: {r.off_profile_ok}")
    if p.heard_as:
        out.append(f"evidence quotes that contain a misheard term: {r.misheard_quotes}")
    out.append("mechanical problems: " + ("none" if not r.problems else ""))
    out += [f"   - {x}" for x in r.problems]
    out.append(f"second tries: {len(r.retries)}")
    out += [f"   - {x}" for x in r.retries]
    out.append(f"turns that fell back: {len(r.fallbacks)}")
    out += [f"   - {x}" for x in r.fallbacks]
    if n := r.plain_nos:
        out.append(
            f'plain "no" answers (judged by a model): {n.count} of {n.answers}, longest run '
            f"{n.longest_run}, lines {', '.join(map(str, n.lines)) or 'none'}"
        )
    out.append("hints for the recruiter read (by rule): " + ("none" if not r.hints else ""))
    out += [f"   - {x}" for x in r.hints]
    s = r.replies
    out.append(
        f"turns: {r.candidate_turns} candidate turns, closed properly: {r.done}; reading the "
        f"transcript: {r.minutes_reading:.1f} min"
    )
    out.append(
        f"reply times: n={s.count} mean={s.mean:.1f}s median={s.median:.1f}s max={s.max:.1f}s"
    )
    c = r.cost
    out.append(
        f"cost: interview ${c.interview:.4f}, scoring ${c.scoring:.4f}, candidate player "
        f"${c.player:.4f} (real candidates cost nothing), resume parse ${c.setup:.4f}; "
        f"system (interview+scoring) ${c.system:.4f}, all ${c.total:.4f}"
    )
    return "\n".join(out) + "\n"


# ---- the command --------------------------------------------------------------------------------


def _ledger(out_dir: Path) -> Path:
    return out_dir / "ledger.jsonl"


def spent(out_dir: Path) -> float:
    path = _ledger(out_dir)
    if not path.exists():
        return 0.0
    return sum(json.loads(line)["usd"] for line in path.read_text().splitlines() if line)


def _record(out_dir: Path, what: str, usd: float) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    with _ledger(out_dir).open("a") as f:
        f.write(json.dumps({"at": datetime.now(UTC).isoformat(), "what": what, "usd": usd}) + "\n")


async def simulate(
    slugs: list[str],
    *,
    embedder_kind: str = "bge-large",
    out_dir: Path = OUT_DIR,
    budget: float = DEFAULT_BUDGET,
    player_model: str | None = None,
    echo=print,
) -> list[RunResult]:
    """Run the personas one after another in a throwaway database. Prints and saves each report."""
    settings = get_settings()
    personas = [load_persona(s) for s in slugs]
    role_files = load_roles()
    known = {r.slug for r in role_files}
    for p in personas:
        if p.expected_top_role and p.expected_top_role not in known:
            raise ValueError(f"{p.slug}: expected role {p.expected_top_role!r} is not a role file")
    embedder, label = build_embedder(embedder_kind)
    echo(f"embedder: {label}")
    if spent(out_dir) >= budget:
        raise BudgetExhausted(f"${spent(out_dir):.2f} of the ${budget:.2f} budget is already spent")
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    results: list[RunResult] = []
    async with throwaway_database(settings.database_url, settings.test_database_url) as url:
        engine = create_async_engine(url)
        sm = async_sessionmaker(engine, expire_on_commit=False)
        player_name = player_model or settings.interview_model
        models = {"interviewer": settings.interview_model, "scoring": settings.scoring_model,
                  "player": player_name}  # fmt: skip
        ingest_llm = build_llm("ingest", sm)
        try:
            async with sm() as db:
                before = datetime.now(UTC)
                owner_id, roles = await build_world(db, ingest_llm, embedder, role_files)
                rows = await db.scalars(select(LLMCall).where(LLMCall.created_at >= before))
                ingest_cost = sum(
                    call_cost(c.model, c.input_tokens, c.output_tokens, c.cache_read_tokens,
                              c.cache_creation_tokens) for c in rows
                )  # fmt: skip
            _record(out_dir, "roles", ingest_cost)
            echo(f"roles ingested once: {len(roles)} (${ingest_cost:.4f})")
            for persona in personas:
                if spent(out_dir) >= budget:
                    raise BudgetExhausted(
                        f"the ${budget:.2f} budget is spent; stopped before {persona.slug}"
                    )
                echo(f"\n=== {persona.slug} ===")
                result = await run_persona(
                    persona, owner_id=owner_id, roles=roles, sessionmaker=sm, embedder=embedder,
                    embedder_label=label, interview_llm=build_llm("interview", sm),
                    scoring_llm=build_llm("scoring", sm), ingest_llm=ingest_llm,
                    player_llm=AnthropicLLM(model=player_name, sessionmaker=sm), models=models,
                )  # fmt: skip
                report = render_report(result)
                out_dir.mkdir(parents=True, exist_ok=True)
                path = out_dir / f"{stamp}-{persona.slug}.txt"
                path.write_text(report)
                _record(out_dir, persona.slug, result.cost.total)
                echo(report)
                echo(f"saved: {path}  (spent so far ${spent(out_dir):.4f} of ${budget:.2f})")
                results.append(result)
        finally:
            await engine.dispose()
    if len(results) > 1:
        echo("\n" + render_summary(results))
    return results


def render_summary(results: list[RunResult]) -> str:
    head = "persona | expected | top | score | false | missed | not asked | flags | turns | min | $"
    lines = [head]
    for r in results:
        j = r.judgment
        flags = "/".join("ok" if f[3] else "WRONG" for f in r.flags) or "-"
        top = r.top_slug + ("(tie)" if r.top_tied else "")
        lines.append(
            f"{r.persona.slug} | {r.persona.expected_top_role} | {top} | "
            f"{max(r.scores.values(), default=0)} | {len(j.false_credit)} | "
            f"{len(j.missed_credit)} | "
            f"{len(j.not_asked)} | {flags} | {r.candidate_turns} | {r.minutes_reading:.1f} | "
            f"${r.cost.system:.3f}+${r.cost.player:.3f}"
        )
    return "\n".join(lines)


def all_slugs() -> list[str]:
    return persona_slugs()

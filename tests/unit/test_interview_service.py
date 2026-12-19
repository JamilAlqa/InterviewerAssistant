"""Interviews in the database: start, one exchange at a time, finish."""

import asyncio
import uuid

import pytest
from sqlalchemy import func, select, text, update

from app.db.models import (
    Candidate,
    CandidateChunk,
    Interview,
    LLMCall,
    Recruiter,
    Resume,
    Role,
    RoleRequirement,
    StageEvent,
    TrendPoint,
)
from app.db.models import Turn as TurnRow
from app.embeddings.fake import FakeEmbedder
from app.interview import service
from app.interview.engine import FALLBACKS
from app.interview.service import (
    AnswerInProgressError,
    InvalidAnswerError,
    NoOpenRolesError,
    StaleAnswerError,
    run_turn,
    start_interview,
)
from app.interview.state import InterviewFinishedError, InterviewState
from app.llm.client import FakeLLM, LLMError
from tests.unit.interview_helpers import card, covers, decision, profile, unit


async def seed(db, n_roles=2, status="open", resume_axis=0, **cand):
    owner = Recruiter(email=f"{uuid.uuid4()}@x.test", password_hash="x")
    db.add(owner)
    await db.flush()
    roles = []
    for i in range(n_roles):
        c = card(f"Role{i}", musts=3)
        role = Role(owner_id=owner.id, status=status, title=c.title, jd_text="jd",
                    card=c.model_dump())  # fmt: skip
        db.add(role)
        await db.flush()
        db.add_all(
            RoleRequirement(role_id=role.id, kind=kind, label=kind, embedding=unit(axis))
            for kind, axis in (("must", i), ("nice", 900))
        )
        roles.append(role)
    base = dict(profile=profile().model_dump(), name="Dana Whitfield", email="dana@example.com",
                stage="resume_in")  # fmt: skip
    candidate = Candidate(owner_id=owner.id, **(base | cand))
    db.add(candidate)
    await db.flush()
    resume = Resume(candidate_id=candidate.id, s3_key="k")
    db.add(resume)
    await db.flush()
    db.add(CandidateChunk(candidate_id=candidate.id, source="resume", resume_id=resume.id,
                          text="resume", embedding=unit(resume_axis)))  # fmt: skip
    await db.commit()
    return candidate, roles


async def turns_of(db, interview_id):
    q = select(TurnRow).where(TurnRow.interview_id == interview_id).order_by(TurnRow.n)
    return (await db.scalars(q)).all()


async def points_of(db, interview_id, turn_n):
    q = select(TrendPoint).where(
        TrendPoint.interview_id == interview_id, TrendPoint.turn_n == turn_n
    )
    return {p.role_id: p.score for p in await db.scalars(q)}


async def set_state(db, interview, **kw):
    state = InterviewState.model_validate(interview.state).model_copy(update=kw)
    interview.state = state.model_dump(mode="json")
    await db.commit()


# --- start ---


async def test_start_saves_interview_first_turn_trend_and_stage(session):
    cand, roles = await seed(session)
    interview, turn = await start_interview(session, cand.id, FakeEmbedder())
    assert (interview.mode, interview.status) == ("text", "in_progress")
    assert turn.text.startswith("Hi Dana")
    (row,) = await turns_of(session, interview.id)
    assert (row.n, row.speaker, row.text, row.phase) == (1, "interviewer", turn.text, "opening")
    assert row.started_at and row.ended_at
    assert await points_of(session, interview.id, 0) == {roles[0].id: 1.0, roles[1].id: 0.0}
    await session.refresh(cand)
    assert cand.stage == "interview_started"
    ev = (await session.scalars(select(StageEvent))).one()
    assert (ev.from_stage, ev.to_stage) == ("resume_in", "interview_started")
    assert InterviewState.model_validate(interview.state).phase == "opening"


@pytest.mark.parametrize("kw", [dict(n_roles=0), dict(status="draft"), dict(status="closed")])
async def test_start_without_open_roles_is_a_clear_error(session, kw):
    cand, _ = await seed(session, **kw)
    with pytest.raises(NoOpenRolesError, match="no open roles"):
        await start_interview(session, cand.id, FakeEmbedder())
    assert await session.scalar(select(func.count()).select_from(Interview)) == 0


async def test_start_ignores_other_owners_roles(session):
    await seed(session, n_roles=2)
    cand, roles = await seed(session, n_roles=1)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    assert InterviewState.model_validate(interview.state).role_ids == [roles[0].id]


async def test_start_unknown_candidate(session):
    with pytest.raises(LookupError):
        await start_interview(session, uuid.uuid4(), FakeEmbedder())


async def test_more_than_12_open_roles_keeps_top_12_by_resume_trend(session):
    cand, roles = await seed(session, n_roles=14, resume_axis=13)
    # Make role 5 point away from the resume, so it and one other role rank lowest.
    away = [-1.0 if i == 13 else 0.0 for i in range(1024)]
    for role in (roles[5], roles[0]):
        req = await session.scalar(
            select(RoleRequirement).where(
                RoleRequirement.role_id == role.id, RoleRequirement.kind == "must"
            )
        )
        req.embedding = away
    await session.commit()
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    state = InterviewState.model_validate(interview.state)
    expected = {r.id for i, r in enumerate(roles) if i not in (0, 5)}
    assert set(state.roles_in_play) == set(state.role_ids) == expected
    assert set(await points_of(session, interview.id, 0)) == expected


async def test_start_does_not_move_a_later_stage_back(session):
    cand, _ = await seed(session, stage="reviewed")
    await start_interview(session, cand.id, FakeEmbedder())
    await session.refresh(cand)
    assert cand.stage == "reviewed"


async def test_start_returns_the_interview_in_progress(session):
    cand, _ = await seed(session)
    first, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision("Good. What is next?")])
    await run_turn(first.id, "a full answer", db=session, llm=llm, embedder=FakeEmbedder())
    again, turn = await start_interview(session, cand.id, FakeEmbedder())
    assert again.id == first.id
    assert (turn.text, turn.phase, turn.done) == ("Good. What is next?", "opening", False)
    assert len(await turns_of(session, first.id)) == 3


async def test_start_again_switches_the_mode(session):
    cand, _ = await seed(session)
    first, _ = await start_interview(session, cand.id, FakeEmbedder(), mode="voice")
    again, _ = await start_interview(session, cand.id, FakeEmbedder(), mode="text")
    await session.refresh(again)
    assert (again.id, again.mode) == (first.id, "text")


async def test_old_shape_state_can_be_continued(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    interview.state = {k: v for k, v in interview.state.items() if k != "last_active_at"}
    await session.commit()
    again, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision("Fine. What next?")])
    args = dict(db=session, llm=llm, embedder=FakeEmbedder())
    assert (await run_turn(again.id, "a full answer", **args)).text == "Fine. What next?"


async def test_completed_interview_does_not_block_a_new_one(session):
    cand, _ = await seed(session)
    first, _ = await start_interview(session, cand.id, FakeEmbedder())
    first.status = "completed"
    await session.commit()
    again, _ = await start_interview(session, cand.id, FakeEmbedder())
    assert again.id != first.id


# --- one exchange ---


async def test_run_turn_saves_both_turns_state_chunk_and_trend(session):
    cand, roles = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision("Thanks. What next?", **covers("current_role"))])
    answer = "I run data pipelines"
    turn = await run_turn(interview.id, answer, db=session, llm=llm, embedder=FakeEmbedder())
    assert (turn.text, turn.done) == ("Thanks. What next?", False)
    assert llm.calls[0]["interview_id"] == interview.id

    rows = await turns_of(session, interview.id)
    assert [(r.n, r.speaker) for r in rows] == [
        (1, "interviewer"), (2, "candidate"), (3, "interviewer"),
    ]  # fmt: skip
    assert rows[1].text == answer
    times = [t for r in rows for t in (r.started_at, r.ended_at)]
    assert times == sorted(times)
    await session.refresh(interview)
    state = InterviewState.model_validate(interview.state)
    assert (state.turn_count, state.covered_topics) == (1, ["current_role"])
    chunk = await session.scalar(select(CandidateChunk).where(CandidateChunk.source == "turn"))
    assert (chunk.turn_id, chunk.text) == (rows[1].id, answer)
    assert set(await points_of(session, interview.id, 2)) == {r.id for r in roles}


async def test_second_turn_sees_the_saved_conversation(session):
    cand, _ = await seed(session)
    interview, first = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision("One. What is next?"), decision("Two. Who used it?")])
    for answer in ("the first full answer", "the second full answer"):
        await run_turn(interview.id, answer, db=session, llm=llm, embedder=FakeEmbedder())
    contents = [m["content"] for m in llm.calls[1]["messages"][1:4]]
    assert contents == [first.text, "the first full answer", "One. What is next?"]


async def test_failed_calls_still_save_the_exchange(session):
    class Broken:
        async def embed(self, texts):
            raise RuntimeError("down")

    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    turn = await run_turn(
        interview.id, "a full answer", db=session, llm=FakeLLM([LLMError("x")]), embedder=Broken()
    )
    assert turn.text in FALLBACKS
    assert len(await turns_of(session, interview.id)) == 3
    assert await points_of(session, interview.id, 2) == {}


async def test_role_closed_mid_interview_stays_in_this_interview(session):
    cand, roles = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    roles[0].status = "closed"
    await session.commit()
    llm = FakeLLM([decision()])
    await run_turn(interview.id, "a full answer", db=session, llm=llm, embedder=FakeEmbedder())
    assert str(roles[0].id) in llm.calls[0]["system"]


@pytest.mark.parametrize("bad", ["", "  \n ", "x" * 4001])
async def test_empty_or_oversized_answer_is_refused(session, bad):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    with pytest.raises(InvalidAnswerError):
        await run_turn(interview.id, bad, db=session, llm=FakeLLM([]), embedder=FakeEmbedder())
    assert len(await turns_of(session, interview.id)) == 1


async def test_4000_characters_is_accepted(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision()])
    await run_turn(interview.id, "x" * 4000, db=session, llm=llm, embedder=FakeEmbedder())


async def test_unknown_interview(session):
    with pytest.raises(LookupError):
        await run_turn(uuid.uuid4(), "hi", db=session, llm=FakeLLM([]), embedder=FakeEmbedder())


async def test_answer_to_a_question_not_seen_is_refused(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    args = dict(db=session, llm=FakeLLM([decision()]), embedder=FakeEmbedder())
    await run_turn(interview.id, "a full answer", last_seen_n=1, **args)
    interview_id = interview.id
    with pytest.raises(StaleAnswerError):
        await run_turn(interview_id, "a full answer", last_seen_n=1, **args)
    assert len(await turns_of(session, interview_id)) == 3


# --- finish ---


async def test_correction_survives_a_failed_goodbye_in_the_transcript(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    await set_state(session, interview, phase="close")
    llm = FakeLLM([LLMError("x")])
    turn = await run_turn(
        interview.id, "Make it three weeks", db=session, llm=llm, embedder=FakeEmbedder()
    )
    assert turn.done
    assert (await turns_of(session, interview.id))[1].text == "Make it three weeks"


async def test_done_completes_interview_moves_stage_and_copies_email(session):
    cand, _ = await seed(session, email=None, profile=profile(email=None).model_dump())
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    await set_state(session, interview, phase="close", facts={"email": "dana@new.test"})
    args = dict(db=session, embedder=FakeEmbedder())
    turn = await run_turn(
        interview.id, "All correct", llm=FakeLLM([decision("Thanks. Goodbye.")]), **args
    )
    assert turn.done
    await session.refresh(interview)
    await session.refresh(cand)
    assert interview.status == "completed"
    assert interview.ended_at is not None
    assert (cand.stage, cand.email) == ("interview_done", "dana@new.test")
    q = select(StageEvent.to_stage).where(StageEvent.candidate_id == cand.id)
    assert set(await session.scalars(q)) == {"interview_started", "interview_done"}
    with pytest.raises(InterviewFinishedError):
        await run_turn(interview.id, "one more thing", llm=FakeLLM([]), **args)


async def test_done_keeps_an_existing_email(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    await set_state(session, interview, phase="close", facts={"email": "other@new.test"})
    llm = FakeLLM([decision("Thanks. Goodbye.")])
    await run_turn(interview.id, "All correct", db=session, llm=llm, embedder=FakeEmbedder())
    await session.refresh(cand)
    assert cand.email == "dana@example.com"


async def test_email_typed_at_sign_up_is_not_asked_for_again(session):
    cand, _ = await seed(session, profile=profile(email=None).model_dump())
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision()])
    await run_turn(interview.id, "a full answer", db=session, llm=llm, embedder=FakeEmbedder())
    left = llm.calls[0]["messages"][-1]["content"].split("Topics left:")[1].splitlines()[0]
    assert "email" not in left


# --- two real connections ---


class LoggingLLM:
    """Writes an llm_calls row through its own connection during the call, like AnthropicLLM."""

    def __init__(self, sessionmaker, delay=0.0):
        self.sessionmaker = sessionmaker
        self.delay = delay

    async def parse(self, *, purpose, interview_id, **kw):
        await asyncio.sleep(self.delay)
        async with self.sessionmaker() as s, s.begin():
            await s.execute(text("SET LOCAL lock_timeout = '2s'"))
            s.add(LLMCall(interview_id=interview_id, purpose=purpose, model="stub"))
        return decision()


async def test_llm_call_row_can_be_written_while_the_interview_is_locked(committed_db):
    async with committed_db() as db:
        cand, _ = await seed(db)
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())
    async with committed_db() as db:
        llm = LoggingLLM(committed_db)
        await run_turn(interview.id, "a full answer", db=db, llm=llm, embedder=FakeEmbedder())
    async with committed_db() as db:
        assert await db.scalar(select(LLMCall.interview_id)) == interview.id


async def test_simultaneous_answers_are_taken_one_after_the_other(committed_db):
    async with committed_db() as db:
        cand, _ = await seed(db)
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())

    async def submit(answer):
        async with committed_db() as db:
            # A stale copy in this session must not be trusted once the lock is ours.
            stale = await db.get(Interview, interview.id)
            llm = LoggingLLM(committed_db, delay=0.2)
            await run_turn(stale.id, answer, db=db, llm=llm, embedder=FakeEmbedder())
            assert stale.state["turn_count"] in (1, 2)

    await asyncio.gather(submit("the one full answer"), submit("the other full answer"))
    async with committed_db() as db:
        rows = await turns_of(db, interview.id)
        assert [r.n for r in rows] == [1, 2, 3, 4, 5]
        assert [r.speaker[0] for r in rows] == ["i", "c", "i", "c", "i"]
        saved = await db.get(Interview, interview.id)
        assert InterviewState.model_validate(saved.state).turn_count == 2


async def test_waiting_for_a_busy_interview_ends_in_a_clear_error(committed_db, monkeypatch):
    monkeypatch.setattr(service, "LOCK_WAIT_MS", 100)
    async with committed_db() as db:
        cand, _ = await seed(db)
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())
    async with committed_db() as holder, committed_db() as db:
        await holder.execute(
            select(Interview).where(Interview.id == interview.id).with_for_update(key_share=True)
        )
        args = dict(db=db, llm=FakeLLM([decision()]), embedder=FakeEmbedder())
        with pytest.raises(AnswerInProgressError, match="still working on your last answer"):
            await run_turn(interview.id, "a full answer", **args)
        # The session still works, and so does the next try once the lock is free.
        assert await db.scalar(select(func.count()).select_from(Interview)) == 1
        await holder.rollback()
        assert (await run_turn(interview.id, "a full answer", **args)).text


@pytest.mark.parametrize("case", ["stale", "finished"])
async def test_refused_answer_does_not_keep_the_interview_locked(committed_db, case):
    async with committed_db() as db:
        cand, _ = await seed(db)
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())
        if case == "finished":
            interview.status = "completed"
            await db.commit()
    error = StaleAnswerError if case == "stale" else InterviewFinishedError
    async with committed_db() as db, committed_db() as other:
        with pytest.raises(error):
            await run_turn(interview.id, "a full answer", last_seen_n=0, db=db, llm=FakeLLM([]),
                           embedder=FakeEmbedder())  # fmt: skip
        # `db` is still open; another connection can take the row at once.
        await other.execute(
            select(Interview).where(Interview.id == interview.id).with_for_update(nowait=True)
        )


async def test_start_without_roles_does_not_keep_the_candidate_locked(committed_db):
    async with committed_db() as db:
        cand, _ = await seed(db, n_roles=0)
    async with committed_db() as db, committed_db() as other:
        with pytest.raises(NoOpenRolesError):
            await start_interview(db, cand.id, FakeEmbedder())
        await other.execute(
            select(Candidate).where(Candidate.id == cand.id).with_for_update(nowait=True)
        )


async def test_lock_wait_limit_does_not_stay_on_the_transaction(committed_db):
    seen = []

    class Peek(FakeEmbedder):
        def __init__(self, db):
            self.db = db

        async def embed(self, texts):
            seen.append(await self.db.scalar(text("SHOW lock_timeout")))
            return await super().embed(texts)

    async with committed_db() as db:
        cand, _ = await seed(db)
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())
        llm = FakeLLM([decision()])
        await run_turn(interview.id, "a full answer", db=db, llm=llm, embedder=Peek(db))
    assert seen == ["0"]


async def test_simultaneous_starts_give_one_interview(committed_db):
    async with committed_db() as db:
        cand, _ = await seed(db)

    async def start():
        async with committed_db() as db:
            return await start_interview(db, cand.id, FakeEmbedder())

    results = await asyncio.gather(*(start() for _ in range(4)))
    assert len({interview.id for interview, _ in results}) == 1
    assert len({turn.text for _, turn in results}) == 1
    async with committed_db() as db:
        assert await db.scalar(select(func.count()).select_from(Interview)) == 1


async def test_changes_made_during_the_model_call_are_not_overwritten(committed_db):
    """The recruiter moves the stage and an email arrives while the model is speaking."""
    async with committed_db() as db:
        cand, _ = await seed(db, email=None, profile=profile(email=None).model_dump())
        interview, _ = await start_interview(db, cand.id, FakeEmbedder())
        await set_state(db, interview, phase="close", facts={"email": "dana@said.test"})

    class Meanwhile:
        async def parse(self, **kw):
            async with committed_db() as s, s.begin():
                await s.execute(
                    update(Candidate)
                    .where(Candidate.id == cand.id)
                    .values(stage="reviewed", email="dana@typed.test")
                )
            return decision("Thanks. Goodbye.")

    async with committed_db() as db:
        await run_turn(interview.id, "All good", db=db, llm=Meanwhile(), embedder=FakeEmbedder())
    async with committed_db() as db:
        now = await db.get(Candidate, cand.id)
        assert (now.stage, now.email) == ("reviewed", "dana@typed.test")


# --- errors in our own code ---


async def test_the_answer_is_saved_when_our_own_code_fails(session, monkeypatch):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    real = service.InterviewEngine._apply

    def broken(*a, **kw):
        raise KeyError("boom")

    monkeypatch.setattr(service.InterviewEngine, "_apply", broken)
    llm = FakeLLM([decision("Who used it?"), decision("Who read it?")])
    turn = await run_turn(interview.id, "I ran it all", db=session, llm=llm,
                          embedder=FakeEmbedder())  # fmt: skip
    assert turn.text == FALLBACKS[0]
    monkeypatch.setattr(service.InterviewEngine, "_apply", real)
    turn = await run_turn(interview.id, "And more", db=session, llm=llm, embedder=FakeEmbedder())
    assert turn.text == "Who read it?"
    rows = await turns_of(session, interview.id)
    assert [r.text for r in rows if r.speaker == "candidate"] == ["I ran it all", "And more"]


async def test_an_interview_goes_on_without_a_role_whose_row_is_gone(session):
    cand, roles = await seed(session, n_roles=3)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    ghost = uuid.uuid4()
    await set_state(session, interview, role_ids=[ghost, roles[0].id],
                    roles_in_play=[ghost, roles[0].id])  # fmt: skip
    turn = await run_turn(interview.id, "I ran it", db=session, llm=FakeLLM([decision("Who?")]),
                          embedder=FakeEmbedder())  # fmt: skip
    assert turn.text == "Who?"
    await session.refresh(interview)
    assert InterviewState.model_validate(interview.state).role_ids == [roles[0].id]


@pytest.mark.parametrize("broken", [False, True])
async def test_an_interview_without_any_role_left_ends_politely(session, broken):
    """Also when the saved state cannot be read at all: the answer is kept all the same."""
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    if broken:
        interview.state = {"phase": "unknown"}
        await session.commit()
    else:
        ghost = uuid.uuid4()
        await set_state(session, interview, role_ids=[ghost], roles_in_play=[ghost])
    phases = []
    for _ in range(2):
        turn = await run_turn(interview.id, "I ran it", db=session, llm=FakeLLM([]),
                              embedder=FakeEmbedder())  # fmt: skip
        phases.append(turn.phase)
    await session.refresh(interview)
    assert phases == ["close", "done"] and interview.status == "completed"
    assert len(await turns_of(session, interview.id)) == 5


# --- fix round 4: a failed save, NUL characters, a role card that does not validate ---


async def test_a_failed_save_is_logged_with_its_traceback_and_raised(session, monkeypatch, caplog):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())

    async def boom(*a, **kw):
        raise RuntimeError("the disk is full")

    monkeypatch.setattr(session, "flush", boom)
    with caplog.at_level("ERROR"), pytest.raises(RuntimeError, match="disk is full"):
        await run_turn(interview.id, "I ran it", db=session, llm=FakeLLM([decision("Who?")]),
                       embedder=FakeEmbedder())  # fmt: skip
    errors = [r for r in caplog.records if r.levelname == "ERROR"]
    assert errors and errors[0].exc_info and "disk is full" in caplog.text


async def test_nul_characters_are_removed_before_anything_uses_the_answer(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    llm = FakeLLM([decision("Who used it?")])
    await run_turn(interview.id, "I ran\x00 it\x00", db=session, llm=llm, embedder=FakeEmbedder())
    rows = await turns_of(session, interview.id)
    assert rows[1].text == "I ran it"
    assert "\x00" not in str(llm.calls[0]["messages"])


async def test_an_answer_of_nothing_but_nul_is_empty(session):
    cand, _ = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    with pytest.raises(InvalidAnswerError):
        await run_turn(interview.id, "\x00\x00", db=session, llm=FakeLLM([]),
                       embedder=FakeEmbedder())  # fmt: skip
    assert len(await turns_of(session, interview.id)) == 1


async def test_a_role_card_that_does_not_validate_is_a_missing_role(session):
    cand, roles = await seed(session, n_roles=3)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    roles[0].card = {"title": "no other fields"}
    await session.commit()
    turn = await run_turn(interview.id, "I ran it", db=session, llm=FakeLLM([decision("Who?")]),
                          embedder=FakeEmbedder())  # fmt: skip
    assert turn.text == "Who?"
    await session.refresh(interview)
    assert roles[0].id not in InterviewState.model_validate(interview.state).role_ids


async def test_an_interview_whose_every_card_is_broken_ends_politely(session):
    cand, roles = await seed(session)
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    for r in roles:
        r.card = {"title": "broken"}
    await session.commit()
    phases = [
        (await run_turn(interview.id, "I ran it", db=session, llm=FakeLLM([]),
                        embedder=FakeEmbedder())).phase  # fmt: skip
        for _ in range(2)
    ]
    assert phases == ["close", "done"]


async def test_start_leaves_out_a_role_whose_card_does_not_validate(session):
    cand, roles = await seed(session, n_roles=2)
    roles[0].card = {"title": "broken"}
    await session.commit()
    interview, _ = await start_interview(session, cand.id, FakeEmbedder())
    assert InterviewState.model_validate(interview.state).role_ids == [roles[1].id]

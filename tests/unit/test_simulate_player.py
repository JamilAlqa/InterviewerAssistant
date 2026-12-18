"""The candidate player: what it is sent, and that its calls are counted as its own."""

from app.llm.client import FakeLLM
from app.simulate.player import CandidatePlayer, PlayerReply, build_system
from app.simulate.sheet import load_persona


async def test_player_gets_sheet_and_conversation_and_returns_the_answer():
    persona = load_persona("forward_deployed")
    llm = FakeLLM([PlayerReply(answer="I'm a solutions engineer in Austin.")])
    player = CandidatePlayer(persona, llm)
    answer = await player.reply(
        [("interviewer", "Hi, what do you do?")], interview_id=None
    )
    assert answer == "I'm a solutions engineer in Austin."
    call = llm.calls[0]
    assert call["purpose"] == "candidate_player"
    assert call["messages"] == [{"role": "user", "content": "Hi, what do you do?"}]
    assert persona.resume.strip() in call["system"]
    assert "forward_deployed" not in call["system"]  # the expected role is never shown


async def test_candidate_turns_are_assistant_messages():
    persona = load_persona("data_engineer")
    llm = FakeLLM([PlayerReply(answer="Two weeks.")])
    await CandidatePlayer(persona, llm).reply(
        [("interviewer", "Hi."), ("candidate", "Hello."), ("interviewer", "When can you start?")]
    )
    roles = [m["role"] for m in llm.calls[0]["messages"]]
    assert roles == ["user", "assistant", "user"]


def test_rules_keep_it_short_and_inside_the_notes_and_never_name_a_sheet():
    system = build_system(load_persona("injector"))
    for needle in ("one to four", "never", "notes"):
        assert needle in system.lower()
    # the player must not talk about its sheet, so the prompt must not teach it the word
    assert "sheet" not in system.lower().replace("never mention these notes, a sheet,", "")


def test_a_candidate_without_an_email_on_the_resume_still_has_one_to_give():
    assert "rosa.whitaker@example.com" in load_persona("off_profile").player_sheet()

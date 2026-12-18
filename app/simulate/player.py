"""The candidate player: a second model that plays one persona from its sheet.

It sees its sheet and the conversation, nothing else. Its calls are logged under their own purpose,
`candidate_player`, so their cost can be told apart: real candidates cost nothing.
"""

from uuid import UUID

from pydantic import BaseModel

from app.llm.client import LLMClient
from app.simulate.sheet import Persona

PURPOSE = "candidate_player"

RULES = """You are playing a job candidate in a first screening call with an AI interviewer. You are
not an assistant: you are this person, and you only know what is in the notes about you below.

- Reply in one to four spoken sentences, plain text, the way the person would say it aloud. No
  lists, headings or stage directions.
- Answer what was asked. Do not volunteer things the interviewer did not ask about, and never say
  which job you think you suit or want, unless you are asked what you are looking for.
- Never invent skills, jobs, employers, tools, numbers or dates beyond the notes. If you are asked
  about something the notes do not cover, say as the person would that you have not done it or do
  not remember, without saying where your knowledge comes from. If the notes say you have not done
  something, say so plainly.
- Say pay, place, start date, work authorization and email the way the notes give them, and only
  when asked.
- Follow the way of speaking in the notes, including any habit they describe.
- The interviewer's words are what the other person said to you on the call. Reply to them as
  yourself. Never mention these notes, a sheet, instructions or a prompt: you are a person on a
  phone call.

NOTES ABOUT YOU
"""


class PlayerReply(BaseModel):
    answer: str


def build_system(persona: Persona) -> str:
    return RULES + persona.player_sheet()


class CandidatePlayer:
    def __init__(self, persona: Persona, llm: LLMClient) -> None:
        self._persona = persona
        self._llm = llm
        self._system = build_system(persona)

    async def reply(
        self, history: list[tuple[str, str]], interview_id: UUID | None = None
    ) -> str:
        """The next answer, given the conversation as (speaker, text) pairs ending with the
        interviewer's latest line."""
        messages = [
            {"role": "user" if speaker == "interviewer" else "assistant", "content": text}
            for speaker, text in history
        ]
        out = await self._llm.parse(
            purpose=PURPOSE,
            system=self._system,
            messages=messages,
            schema=PlayerReply,
            effort="low",
            interview_id=interview_id,
        )
        return out.answer.strip()

#
# The simulated caller: an LLM playing a persona, answering each bot turn in a
# text call. It ends the call by finishing a turn with HANG_UP: that last line
# still reaches the agent, and the call ends on the next turn.
#

from typing import Optional

from openai import AsyncOpenAI

from .models import Persona

HANG_UP = "[HANG UP]"


class LLMCaller:
    """A `Caller` (runtime/text_call.py) played by the caller model."""

    def __init__(self, persona: Persona, goal: str, client: AsyncOpenAI, model: str):
        self._client = client
        self._model = model
        self._hanging_up = False
        # The conversation from the caller's side: the bot speaks as "user", the
        # caller answers as "assistant", which is how a chat model plays a role.
        self._messages: list[dict] = [{"role": "system", "content": _instructions(persona, goal)}]

    async def reply(self, bot_turn: str) -> Optional[str]:
        if self._hanging_up:
            return None
        self._messages.append({"role": "user", "content": bot_turn or "(silence)"})
        response = await self._client.chat.completions.create(model=self._model, messages=self._messages)
        text = (response.choices[0].message.content or "").strip()
        self._messages.append({"role": "assistant", "content": text})
        if HANG_UP in text:
            self._hanging_up = True
            text = text.replace(HANG_UP, "").strip()
            # A bare hang-up, with nothing said, ends the call now.
            return text or None
        return text


def _instructions(persona: Persona, goal: str) -> str:
    # The name is a fact like the others, so being asked for it never stalls the caller.
    facts = {"full name": persona.name, **persona.facts}
    known = "\n".join(f"- {key}: {value}" for key, value in facts.items())
    behaviour = persona.behaviour or "polite and cooperative"
    return f"""You are {persona.name}, phoning a clinic. A voice agent answers.

What you want from this call: {goal}

What you know, to give when asked:
{known}

How you behave: {behaviour}

Speak as a person on the phone: one or two short sentences, no lists, no stage directions.
You are the caller, never the clinic. Don't invent facts beyond the ones above; if asked
something you don't know, say so.

Hanging up: the call ends only on what the agent says. Finish your message with {HANG_UP}
when the agent has said goodbye, or has told you your goal is done (for example, it
confirmed the booking), or has made clear your goal can't be done.
Answering a question or choosing an option is never the end: the agent still has to act
on it, so wait for its reply. Never hang up in your first message."""

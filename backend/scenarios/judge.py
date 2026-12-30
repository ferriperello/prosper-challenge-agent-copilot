#
# The judge: an LLM that reads one call and gives each rule a verdict, with the
# transcript turn it rests on. It answers with structured output, so verdicts
# come back as typed objects, not text to parse.
#

import json

from openai import AsyncOpenAI
from pydantic import BaseModel

from .models import Expectation, Verdict


class _RuleVerdict(BaseModel):
    rule: int
    passed: bool
    reason: str
    quote: str


class _JudgeAnswer(BaseModel):
    verdicts: list[_RuleVerdict]


INSTRUCTIONS = """You judge a phone call between a clinic's voice agent and a caller.
For each numbered rule, decide whether the agent's behaviour in this call satisfies it.
Judge only the agent, never the caller. A rule about something the call never reached fails.
For each rule give: its number, passed true or false, a one-sentence reason, and the one
transcript turn your verdict rests on, quoted exactly (empty if no turn applies).
The agent's function calls appear in brackets, in the order they happened, with their
results: use them to tell what the agent did from what it said."""


async def judge(rules: list[Expectation], record: dict, client: AsyncOpenAI, model: str) -> list[Verdict]:
    """One verdict per rule, in order, for one call."""
    if not rules:
        return []
    numbered = "\n".join(f"{i}. {rule.rule}" for i, rule in enumerate(rules, start=1))
    response = await client.chat.completions.parse(
        model=model,
        messages=[
            {"role": "system", "content": INSTRUCTIONS},
            {"role": "user", "content": f"Rules:\n{numbered}\n\nCall:\n{_call(record)}"},
        ],
        response_format=_JudgeAnswer,
    )
    answer = response.choices[0].message.parsed
    # `{v.rule: v for v in ...}` maps each rule number to its verdict.
    by_rule = {v.rule: v for v in (answer.verdicts if answer else [])}
    verdicts = []
    for i, rule in enumerate(rules, start=1):
        given = by_rule.get(i)
        if given is None:
            verdicts.append(Verdict(expectation=rule, passed=False, reason="The judge gave no verdict."))
        else:
            verdicts.append(Verdict(expectation=rule, passed=given.passed, reason=given.reason, quote=given.quote or None))
    return verdicts


def _call(record: dict) -> str:
    """The call as the judge reads it: the path, how it ended, then the transcript with
    each function call in its place, so the judge sees what happened before what."""
    lines = [f"Nodes visited: {' → '.join(record.get('nodes', []))}", f"Ended by: {record.get('ended_by')}"]
    lines.append("Transcript:")
    for turn in record.get("transcript", []):
        if turn["role"] == "function_call":
            lines.append(f"(Agent calls {turn['function']}({json.dumps(turn['args'])}) → {json.dumps(turn['result'])})")
        else:
            speaker = "Agent" if turn["role"] == "assistant" else "Caller"
            lines.append(f"{speaker}: {turn['text']}")
    return "\n".join(lines)

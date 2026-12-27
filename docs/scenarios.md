# Scenarios and text calls

A scenario is a test for an agent: a simulated caller talks to it, and checks decide whether the call went as it should. Scenarios run as **text calls**: the agent on its real runtime, without audio.

## Text calls

`run_text_call(choice, tools, caller, max_turns=20)` in `backend/runtime/text_call.py` runs an agent against a caller in text, and returns a call record with the same shape as a voice call's ([voice-runtime.md](voice-runtime.md), "The call record").

```
caller turn  ->  user aggregator  ->  llm  ->  TurnTracker  ->  assistant aggregator
```

- **The agent runs on the voice call's runtime.** The builder, the LLM service, the context and the `FlowManager` come from the same `CallCore` that `bot.py` uses. Only the pipeline around them differs: no transport, no speech-to-text, no text-to-speech, no RTVI, no idle timeout. A text call that passes predicts a voice call, except for speech recognition errors.
- **Caller turns go in as `LLMMessagesAppendFrame([{"role": "user", ...}], run_llm=True)`**, the same frame a typed turn from the editor becomes.
- **No waiting for audio.** The caller answers as soon as the bot's turn is complete; a booking call takes about ten seconds.
- **A caller** is anything with `async reply(bot_turn) -> str | None` (the `Caller` protocol). `None` hangs up. `ScriptedCaller(lines)` says fixed lines in order, for tests.

## When a bot turn is complete

`TurnTracker` sits after the LLM and sets `turn_done` when the bot's turn is over; `last_turn` holds its text.

- A plain answer is `LLMFullResponseStartFrame`, text frames, `LLMFullResponseEndFrame`.
- **An answer that calls a function (a tool or an edge) ends with an empty `LLMFullResponseEndFrame`**, after `FunctionCallsStartedFrame`. Once every `FunctionCallResultFrame` is back, the LLM runs again.
- So a turn is complete at an `LLMFullResponseEndFrame` whose response started no function call, with none still waiting for its result. The text of every response in the turn counts.

## How a text call ends

The record's `ended_by` says which:

| `ended_by` | When |
|---|---|
| `"agent"` | the call is in an end node and its turn is over; Flows closes the call |
| `"caller"` | the caller's `reply` returned `None` |
| `"turn_limit"` | the caller took `max_turns` turns and the call is still going; the agent never ended it |

- **A turn taken in an end node is never answered.** Its `turn_done` comes just before Flows ends the call, so answering it would send a turn into a closing call. The runner waits up to `END_GRACE_SECS` for the call to close.
- **Agents vary from run to run.** The example agent often never moves on to `confirm` after booking, and sometimes does. A test on a live call must not assert one path.

## Tests

- **`make test`** runs the offline tests in `backend/tests/test_text_call.py`: `TurnTracker` fed frame sequences through Pipecat's `run_test` pipeline, `ScriptedCaller`, and the ending rules with mocks of the core and the worker.
- **`make test-live`** runs the tests marked `live`: real calls on OpenAI, about a cent and ten seconds each. They read `OPENAI_API_KEY` from `backend/.env`, and skip without it. A plain `pytest` leaves them out (`addopts = "-m 'not live'"` in `backend/pyproject.toml`).

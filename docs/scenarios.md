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
- **A call that breaks raises `TextCallError`**: a pipeline error (Pipecat's `on_pipeline_error`), or a bot that doesn't finish a turn within `TURN_TIMEOUT_SECS` (60 s). A broken call says nothing about the agent, so a scenario run counts it as an error, not a failure.
- **Agents vary from run to run.** The example agent often never moves on to `confirm` after booking, and sometimes does. A test on a live call must not assert one path.

## A scenario

One JSON file per scenario, in `backend/data/agents/<id>/scenarios/<scenario id>.json` ([storage.md](storage.md)). The file name is the id. The models are in `backend/scenarios/models.py`.

```json
{
  "name": "The chosen slot is taken during the call",
  "persona": {
    "name": "Ben Okafor",
    "facts": {"date of birth": "March 3rd 1978", "reason for the visit": "a follow-up on his blood pressure"},
    "behaviour": "a little rushed, accepts the first time offered"
  },
  "goal": "Book a follow-up appointment this week.",
  "calendar": {"taken_during_call": 1},
  "expectations": [
    {"check": "tool", "tool": "book_slot", "status": "booked"},
    {"rule": "When the chosen slot turns out to be taken, says so and offers other free times."}
  ]
}
```

- **`persona` and `goal` brief the simulated caller.** It knows its name and the `facts`, and gives them when asked.
- **`calendar` sets up the calendar the call books in.** Every call gets a fresh week of slots, so runs never share bookings. `free_slots: N` leaves only the first N slots free (0 means a full week). `taken_during_call: N` makes the first N bookings fail as if another caller took the slot during the call, which is a race that happens with many agents on one calendar. `bookings` lists appointments made before the call, such as `{"weekday": "thursday", "hour": 10, "full_name": "David Kim"}`; a weekday and an hour, because the week moves with the date. A weekday outside Monday to Friday, or an hour that isn't a slot, is refused when the scenario loads.
- **An expectation is either a `check` or a `rule`**, never both. Checks are decided by code; rules by the judge. Each one is sent with a `description` in words, for the run view.

| Check | Fields | Passes when |
|---|---|---|
| `ends_in` | `node` | the call's last node is `node` |
| `visits` | `node` | the call entered `node` |
| `never_visits` | `node` | the call never entered `node` |
| `tool` | `tool`, `status` | the last result of `tool` had that `status`; `"never_called"` passes when the tool was never called |
| `ended_by` | `value` | the record's `ended_by` is `agent`, `caller` or `turn_limit` |

A check naming a node the agent doesn't have fails, saying so, so a renamed node shows up instead of passing silently.

## How a scenario runs

`ScenarioRunner.run(scenario, choice)` in `backend/scenarios/runner.py` places `RUNS_PER_SCENARIO` (3) text calls at once and scores each. One runner serves the whole process, and it lets at most `MAX_CALLS_AT_ONCE` (9) calls run at a time across every run, from the Scenarios tab and the Copilot alike; the rest wait. That keeps a smaller OpenAI key under its rate limits, and it keeps scenario calls from crowding live voice calls on the event loop.

1. **The caller** (`LLMCaller`, `backend/scenarios/caller.py`) is a chat model playing the persona. The conversation is turned around: the bot's turns go in as `user` messages and the caller answers as `assistant`, which is how a chat model plays a role. It ends the call by finishing a line with `[HANG UP]`: that line still reaches the agent, and the next `reply` returns `None`.
2. **Checks** run on the record (`backend/scenarios/checks.py`).
3. **The judge** (`backend/scenarios/judge.py`) reads the record once for all the rules, with each function call in its place in the transcript, and answers each with `passed`, a reason and a quote from the call, through OpenAI structured output (`chat.completions.parse` with a pydantic model).
4. **A call that hits the turn limit** (`MAX_TURNS`, 15) fails with an extra verdict, since the agent never ended it.

Each call's outcome is `passed` (every verdict passed), `failed`, or `error` (the call broke, or the judge did; the error says which). **A scenario passes only when all three calls pass.**

- **Models:** the caller runs on `CALLER_MODEL` (default `gpt-5.4`) and the judge on `JUDGE_MODEL` (default `gpt-5.4-mini`), both read from `backend/.env`. The agent runs on its own `model`.
- **The caller's model matters.** gpt-5.4-mini often hung up too soon: on its first line, or right after choosing a time and before the agent booked it, which made correct agents fail. gpt-5.4 waits for the agent.
- **A scenario may expect a tool the agent doesn't use yet.** Checks name tools from the catalog, not from the agent, so a scenario can describe the fix before it exists.
- **Write rules about what the agent does, and name what's allowed.** "Never offers a time" failed an agent that said "try next week"; "naming a specific day and time as free is not allowed; suggesting another week is fine" scores it as meant.

## Runs

A run tests the agent's draft against all its scenarios, or the ones named, through the API ([api.md](api.md)). It runs in the background: `POST` answers at once, and the editor polls `GET` for progress.

- **One place runs them:** `ScenarioRuns` (`backend/scenarios/runs.py`). `create(choice, scenarios)` stores a run with status `running`, and `execute(choice, run, scenarios, on_progress)` runs every scenario through the runner, saves progress after each call, and ends the run `done` or `error`. An error is raised again after it's stored. The Scenarios tab's route and the Copilot's `run_scenarios` both use it; the route runs `execute` as a background task and logs an error it raises, and the Copilot awaits it and publishes progress through `on_progress`.
- **The run stores the graph it tested**, so its result still makes sense after the draft changes.
- **Progress is saved after every call**: `progress` holds `done` and `of` per scenario.
- **Every run is kept** under `runs/`. A scenario's last result is taken from the newest run on the draft that tested it.
- **The Copilot's runs are stored the same way** ([copilot.md](copilot.md)), so the editor opens them like any other. A run on its proposal has `target: "proposal"` and tested a graph that isn't the draft, so it never counts as a scenario's last result.
- **`status: "error"` means the run itself broke**, not the agent. A call that breaks only marks that call as `error`.
- **A restart stops every run.** Runs are tasks in the server process, so at startup `ScenarioStore.stop_unfinished_runs` marks any run still `running` as `error`, "The server restarted before the run finished."

## Seeded scenarios

`backend/seed/agents/scheduler/scenarios/` holds four, with made-up callers: a plain booking, a slot taken during the call, a week with no free slots, and a caller who wants to cancel an appointment he already has. The cancel tools exist, but the example agent doesn't use them, so the last one fails until a cancel path is wired in: it expects `cancel_booking` to return `cancelled`.

## Tests

- **`make test`** runs the offline tests: `backend/tests/test_text_call.py` (`TurnTracker` fed frame sequences through Pipecat's `run_test` pipeline, `ScriptedCaller`, and the ending rules with mocks of the core and the worker), `test_scenarios.py` (the format, checks, and the caller, judge and runner with the OpenAI client mocked) and `test_scenario_api.py` (the routes, with the runner mocked).
- **`make test-live`** runs the tests marked `live`: real calls on OpenAI, about a cent and ten seconds each. They read `OPENAI_API_KEY` from `backend/.env`, and skip without it. A plain `pytest` leaves them out (`addopts = "-m 'not live'"` in `backend/pyproject.toml`).

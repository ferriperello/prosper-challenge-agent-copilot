# Tools

A tool is a function the LLM can call that does work and returns a result, without moving the call to another node. A node lists the tools it may use by name, in its `tools` field ([agent-format.md](agent-format.md)).

## How tools are built and passed around

- **`Tool`** (`backend/agent_builder/tool.py`): a name, a description, JSON-schema `properties` and `required`, and `run(args) -> dict`. It knows nothing of Pipecat.
- **The catalog** is a dict from name to `Tool`. `scheduling_tools(calendar)` in `backend/tools/scheduling.py` builds the scheduling tools.
- **`bot.py` builds the catalog once, at import**, and, for each call, passes the recorder's wrapped copies to `AgentBuilder.from_dict(graph, tools, on_node)` ([voice-runtime.md](voice-runtime.md), "The call record"). The validator receives only the names: `validate(data, tools.keys())`. Nothing reads a global catalog, so tests pass their own.
- **The builder** turns each tool a node lists into a Pipecat Flows function. Its handler runs the tool and returns `(result, None)`. `None` as the next node keeps the call where it is.

## Scheduling tools

They work on a `SlotCalendar`, which keeps the slots and the bookings together. Only `SlotCalendar.book` changes them, and it refuses a slot that's taken or doesn't exist.

**The demo calendar** (`SlotCalendar.week_from(date.today())` in `bot.py`):
- the five weekdays starting on the day the server starts (from a Saturday or Sunday, the next Monday);
- six slots a day: 9, 10 and 11 AM, and 2, 3 and 4 PM;
- **one calendar for the whole process.** A slot booked in one call is taken in the next. Everything resets when the server restarts.

**Scenario calendars** are fresh for every call, built by `fresh_tools` in `bot.py` ([scenarios.md](scenarios.md)). `week_from` takes two settings for them:
- `free_slots=N` books every slot after the first N for `"another caller"`, so 0 is a full week;
- `taken_during_call=N` makes the first N `book` attempts fail and mark the slot as taken, as if another caller booked it between `check_availability` and `book_slot`.

**Slots travel as ids and labels.** The LLM doesn't know today's date, so it never computes one:
- the **id**, such as `2026-12-29T10:00`, is what `book_slot` needs;
- the **label**, such as "Tuesday, December 29 at 10 AM", is what the LLM says aloud;
- within one week, a weekday name is never ambiguous, so it's the only filter.

| Tool | Parameters | Result |
|---|---|---|
| `check_availability` | `weekday` (optional): `"monday"` … `"friday"` | `{"slots": [{"id": "2026-12-29T10:00", "label": "Tuesday, December 29 at 10 AM"}, …]}`, free slots only |
| `book_slot` | `slot` (an id from `check_availability`), `full_name`, both required | `{"status": "booked", "slot": …, "label": …}`, or `{"status": "unavailable", "message": …}` when the slot is taken, unknown, or not an id |

## Traps

- **Don't put a tool on an end node.** A node with `end: true` ends the call once the bot's turn is over. A tool call followed by speech in that node can end the call before or after the speech. Book in the node before, as the example agent does in `offer_times`.
- **Labels follow the process locale.** They use `strftime` names (`%A`, `%B`), which are English unless the process sets another locale.

## Adding a tool

1. Write a function `(args: dict) -> dict` over whatever it needs, and wrap it in a `Tool` with a description the LLM can act on.
2. Add it to the catalog `bot.py` builds: to `scheduling_tools`, or to a new builder function in `backend/tools/`.
3. List its name in the `tools` of the nodes that should use it. The validator rejects names that aren't in the catalog.
4. Test `run` directly with pytest, without Pipecat.

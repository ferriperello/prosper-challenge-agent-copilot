# Tools

A tool is a function the LLM can call that does work and returns a result, without moving the call to another node. A node lists the tools it may use by name, in its `tools` field ([agent-format.md](agent-format.md)).

## How tools are built and passed around

- **`Tool`** (`backend/agent_builder/tool.py`): a name, a description, JSON-schema `properties` and `required`, and `run(args) -> dict`. It knows nothing of Pipecat.
- **The catalog** is a dict from name to `Tool`. `scheduling_tools(calendar)` in `backend/tools/scheduling.py` builds the scheduling tools.
- **`bot.py` builds the catalog once, at import**, and passes it to `CallCore`, which, for each call, gives the recorder's wrapped copies to `AgentBuilder.from_dict(graph, tools, on_node)` ([voice-runtime.md](voice-runtime.md), "The call record"). The validator receives only the names: the API routes call `validate(data, tools.keys())`. Nothing reads a global catalog, so tests pass their own.
- **The builder** turns each tool a node lists into a Pipecat Flows function. Its handler runs the tool and returns `(result, None)`. `None` as the next node keeps the call where it is.

## Scheduling tools

They work on a `SlotCalendar`, which keeps the slots and the bookings together. Only `SlotCalendar.book` and `SlotCalendar.cancel` change them: `book` refuses a slot that's taken or doesn't exist, and `cancel` a slot not booked under that name.

**The demo calendar** (`SlotCalendar.week_from(date.today() + timedelta(days=1))` in `bot.py`):
- the five weekdays starting the day after the server starts (from a Saturday or Sunday, the next Monday), so no call is offered a time earlier today that has passed. A server left running for days still offers the week it started with;
- six slots a day: 9, 10 and 11 AM, and 2, 3 and 4 PM;
- **one calendar for the whole process.** A slot booked in one call is taken in the next. Everything resets when the server restarts.
- **Bookings match on the caller's full name only.** `find_booking` and `cancel_booking` take the name, with no second check such as a date of birth. The seed's flagged issue "ask date of birth" is the clinic asking for that, for the Copilot to handle.

**Scenario calendars** are fresh for every call, built by `fresh_tools` in `bot.py` ([scenarios.md](scenarios.md)). `week_from` takes three settings for them:
- `free_slots=N` books every slot after the first N for `"another caller"`, so 0 is a full week;
- `taken_during_call=N` makes the first N `book` attempts fail and mark the slot as taken, as if another caller booked it between `check_availability` and `book_slot`;
- `bookings=[("thursday", 10, "David Kim")]` holds appointments made before the call, by weekday and hour, since the week's dates move. A weekday or hour with no slot raises `ValueError`.

**Slots travel as ids and labels.** The LLM doesn't know today's date, so it never computes one:
- the **id**, such as `2026-12-29T10:00`, is what `book_slot` needs;
- the **label**, such as "Tuesday, December 29 at 10 AM", is what the LLM says aloud;
- within one week, a weekday name is never ambiguous, so it's the only filter.

| Tool | Parameters | Result |
|---|---|---|
| `check_availability` | `weekday` (optional): `"monday"` … `"friday"` | `{"slots": [{"id": "2026-12-29T10:00", "label": "Tuesday, December 29 at 10 AM"}, …]}`, free slots only |
| `book_slot` | `slot` (an id from `check_availability`), `full_name`, both required | `{"status": "booked", "slot": …, "label": …}`, or `{"status": "unavailable", "message": …}` when the slot is taken, unknown, or not an id |
| `find_booking` | `full_name`, required | `{"bookings": [{"id": …, "label": …}, …]}`, the slots booked under that name; empty when none |
| `cancel_booking` | `slot` (an id from `find_booking`), `full_name`, both required | `{"status": "cancelled", "slot": …, "label": …}`, or `{"status": "not_found", "message": …}` when that slot isn't booked under that name, or isn't an id |

- **Cancelling works like booking: look, then act.** `find_booking` gives ids and labels, the agent reads the booking back, and `cancel_booking` takes the id. The LLM never computes a date.
- **Names match ignoring case and extra spaces**, and a booking cancels only under the name it was made with, so a caller can't cancel someone else's slot.
- **Rescheduling is cancel plus book.** There's no tool for it.
- **The seed agent doesn't use the cancel tools.** Its greeting offers to cancel, but nothing in the graph can; that is left for the agent's editor (or the Copilot) to wire in.

## Traps

- **Don't put a tool on an end node.** A node with `end: true` ends the call once the bot's turn is over. A tool call followed by speech in that node can end the call before or after the speech. Book in the node before, as the example agent does in `offer_times`.
- **Labels follow the process locale.** They use `strftime` names (`%A`, `%B`), which are English unless the process sets another locale.

## Adding a tool

1. Write a function `(args: dict) -> dict` over whatever it needs, and wrap it in a `Tool` with a description the LLM can act on.
2. Add it to the catalog `bot.py` builds: to `scheduling_tools`, or to a new builder function in `backend/tools/`.
3. List its name in the `tools` of the nodes that should use it. The validator rejects names that aren't in the catalog.
4. Test `run` directly with pytest, without Pipecat.

# Calls, the funnel and flagged issues

An agent's production data: the calls it took, what they add up to, and what the people who use it reported. The Copilot reads all three to find what's wrong; the canvas overlay paints the funnel.

## The funnel

`funnel(records, version=None)` in `backend/calls/funnel.py` counts over an agent's call records, with no LLM:

| Field | Counts |
|---|---|
| `calls` | the calls counted |
| `nodes` | calls that entered each node, once per call |
| `steps` | calls that went from one node straight to the next, keyed `"offer_times → confirm"` |
| `last_nodes` | calls that ended in each node |
| `ended_by` | how calls ended; `"unknown"` for records written before calls said so |
| `tools` | per tool, each result `status` it answered with, every answer counted; `"returned"` for a result with no status, such as `check_availability`'s |

- **Production calls only.** It keeps `target == "latest"`, the saved version callers reach, so test calls on the draft never skew it. `version` keeps one version; without it, all versions count.
- **Steps are pairs of neighbours in a record's `nodes`**, so every record counts, old or new. Two edges between the same two nodes share one count.
- **One function serves** `GET /agents/{id}/funnel`, the Copilot's `call_stats` tool and the overlay, so they never disagree.

## The seeded calls are generated

`backend/seed/agents/scheduler/calls/` holds 12 calls made by `backend/scripts/generate_calls.py`: the made-up callers in `backend/scripts/personas.json` phone the seeded `scheduler` (version 1) through text calls ([scenarios.md](scenarios.md)), played by the simulated caller. They show the agent's real behaviour, flaws included.

- **One calendar for the batch, calls in order**, as in a real week: later callers find fewer free slots. A persona with `booking` has that appointment on the calendar under their name first.
- **Times are spread** over working hours on the five weekdays before the run, keeping each call's length, and the id is rebuilt from the new time as `CallLog` would. Every record says `"source": "generated"`.
- **Run it by hand** from `backend/`: `uv run python -m scripts.generate_calls`. It needs `OPENAI_API_KEY`, takes about two minutes, costs a few cents, and replaces the batch in the seed. Read the transcripts before committing a new batch; the flagged issues point at call ids in it.
- **The script lives outside `backend/seed/`**, because the whole seed folder is copied into the data folder.
- ***Only made-up callers.*** Never commit a record from `backend/data/`.

## Flagged issues

A flagged issue is a report about an agent from someone who uses it, like a support ticket: `FlaggedIssue` in `backend/calls/feedback.py`.

| Field | Holds |
|---|---|
| `id` | the file name |
| `author` | who reported it, as a role, such as "Front desk, Prosper Clinic" |
| `created_at` | ISO 8601, UTC |
| `text` | the report, in the reporter's words |
| `call_id` | the call it's about, when it's about one |

- **Read only**: only the seed writes them. There's no status yet; whether fixing one marks it, and when, is decided with the Copilot's proposals.
- **The seed has three**: calls that never wrap up after booking (the funnel shows it too), a reschedule that left the caller booked twice (only the transcript shows it), and a new requirement, asking for the date of birth.

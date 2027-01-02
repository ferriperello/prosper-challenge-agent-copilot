# Demo script

An end-to-end walk-through of the Agent Copilot, with the exact messages to type. The seed holds two agents for it: **Demo1 Scheduler** (id `scheduler`), with production calls and flagged issues, for fixing an agent; and **Demo2 Arrange** (id `arrange`), a small agent whose cards are scattered on the canvas, for adding a tool the Copilot lacks. It takes about 20 minutes, most of it the Copilot's rounds. Each round costs a few cents to a dollar in OpenAI calls.

The Copilot's answers vary from run to run. The "You should see" notes describe a typical run; the shape holds even when the words don't.

## Before you start

1. Fill in `backend/.env` (`OPENAI_API_KEY`, `ELEVENLABS_API_KEY`).
2. Start from the seed: stop the backend, delete `backend/data/`, and run `make dev`. The editor is at http://localhost:5173.
3. Check `backend/copilot/tools.py` has no `arrange_nodes` in it (`git status` shows it unchanged). The demo pastes it in at step 9.

## Demo 1: fixing an agent from its calls

### 1. The problem is visible

Open **Demo1 Scheduler**, and switch on **Show calls** on the canvas.

You should see: the funnel painted on the graph. 11 calls reach `offer_times`, only 5 reach `confirm`, and 6 calls end in `offer_times`, which doesn't end a call.

### 2. Detection, reproduction and the fix

Open the Copilot (the floating button, bottom left) and send:

> What's wrong with the calls? Start with the biggest problem: reproduce it with a scenario, fix it, and propose. Leave the rest for later.

You should see, as it works:
- it reads the call funnel, the flagged issues and a few calls;
- it writes a scenario such as "Ends call after successful booking", and runs it on the draft: it fails (0/3, or 1/3 or 2/3, since the flaw is intermittent; passing needs 3/3);
- one `edit_text` on `offer_times`: after `book_slot` returns `booked`, call `select_time`;
- its scenario on the proposal: 3/3; then every scenario on the proposal: booking, no slots and slot taken pass, and "a caller who wants to cancel" still fails, a problem it leaves for later.

### 3. Review

The canvas locks and shows the proposal: `offer_times` is amber, marked Changed.
- The **Changes** tab lists "`offer_times`: task messages changed", and each scenario's score on the proposal. Click a score to open its run in the right column: each call's transcript, checks and verdicts.
- Click the `offer_times` row: the side panel shows the prompt as a word diff, the new sentence underlined.
- The chat sums up: the evidence (6 of 12 calls ended in `offer_times`), the change, the scores, and the flagged issue it addresses.

Click **Accept**.

### 4. A voice test call

Click **Test call**, keep **Draft**, connect, and book an appointment by voice. After the booking, the call moves on: `confirm` lights up, the agent reads the booking back and says goodbye.

### 5. A flagged issue only a transcript shows

Send:

> Now the flagged issue about the reschedule that left the caller booked twice. Reproduce it, fix it, and propose.

You should see: it reads the call the front desk flagged (the funnel counts it as one more good booking), writes "Reschedules by cancelling old appointment" with the caller's old appointment on the calendar, and runs it on the draft: 0/3, because `find_booking` and `cancel_booking` are never called. It adds a reschedule path: an edge from `greeting`, a node that finds the booking, and a node that books the new slot, then cancels the old one. On the proposal: 3/3, the others unchanged.

Review: two green cards, placed beside `greeting`, and their edges. Click **Accept**.

### 6. A rename

Send:

> Rename the node collect_details to collect_patient_details, and propose.

You should see: one `update_node`. The card shows as Changed, and Changes lists "`collect_details` renamed to `collect_patient_details`". The edges into it aren't listed: they only followed the rename. Click **Accept**.

## Demo 2: a tool the Copilot lacks, added live

### 7. A messy canvas

Go back to the agents list and open **Demo2 Arrange**. It books, cancels and tells the opening hours, but its cards are scattered: no two on one row, the booking and cancelling steps mixed together.

### 8. Asking for something it can't do

Open the Copilot and send:

> Can you put the nodes with the same idea in line on the canvas (booking, cancellation...)?

You should see: no tool call that changes anything, and no proposal. It says it can't move cards on the canvas yet, and ends with a **For the developers** note asking for a Copilot tool that arranges nodes on the canvas, with what it takes and returns.

### 9. A developer adds the tool

Wait until no round is running. Then:
1. Open `docs/demo/arrange_nodes_tool.py` and copy every line below its header comment, starting at the indented comment `# A function defined inside ...`.
2. Open `backend/copilot/tools.py`. In `CopilotTools.__init__`, find the line `        self._register_scenarios()` (line 93). Put the cursor at the start of line 94, the blank line after it, and paste. The block is already indented to sit inside `__init__`.
3. Restart the backend, which doesn't reload code: `Ctrl+C` in the `make dev` terminal, then `make dev` again. The conversation is stored, so the chat is still there.

### 10. Asking again

Send:

> The developers added the tool. Can you put the nodes with the same idea in line on the canvas now, and propose?

You should see: one `arrange_nodes` call that places each card in a grid cell, as a tree growing to the right: `greeting` on the left, then one row per path starting one column to its right: booking (`collect_details`, `offer_times`, `booking_done`), cancelling (`find_appointment`, `confirm_cancel`, `cancel_done`), and `clinic_hours`. The Start marker moves to the left of `greeting` and End to the right of the last column, level with `greeting`. Then `propose`. The cards move on the canvas, with no badges, since nothing in the graph changed. Changes lists one row, "Layout: 8 cards moved". Click **Accept**: the cards stay in their new places, and a reload keeps them. The tool takes any grid, so you can also ask for another shape.

Keep the tool in for Demo 3: the new agent arrives arranged with it.

## Demo 3: a new agent from guidelines

### 11. A new agent from guidelines

Go back to the agents list and click **New agent**. Name it "Calder Street Physio", and paste the whole of `docs/samples/physio-clinic-guidelines.md` into **Guidelines (optional)**. Create it.

You should see: the editor opens with the Copilot running. It reads the tool catalog, replaces the starter greeting node with the whole agent in one `write_graph`, writes one scenario per guideline a call can show, runs them, and fixes what fails. Then, unasked, it arranges the cards with `arrange_nodes`, the tool pasted in Demo 2: `greeting` on the left, one row per path to its right. Then it proposes. The canvas draws the new agent in those rows, its new cards green, and Changes ends with the layout row. The summary lists what it didn't build: checking insurance coverage, which no tool does, with a **For the developers** note asking for a `check_insurance_coverage` tool.

### 12. Closing the tab mid-round

While the round in step 11 runs, close the tab, wait a few seconds, and open the agent again. The conversation is there, with the steps done so far, and the round goes on live.

## After the demo

To run the demo again, or before you commit, take the pasted block out: `git restore backend/copilot/tools.py`, then restart the backend, which only drops the tool on a restart. The repo ships without the tool on purpose, so that step 8 shows the Copilot lacking it; left in, the next run would arrange the cards at once, and a commit could ship it (`backend/tests/test_demo_paste.py` fails while `tools.py` holds the block, to catch that). To start from the seed again, stop the backend and delete `backend/data/` too.

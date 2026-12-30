# Storage

Agents, call records and scenarios are JSON files under `backend/data/`. Three classes in `backend/storage/` own them: `AgentStore` for agents, `CallLog` for call records, and `ScenarioStore` for scenarios and their runs. Each consumer gets only the one it needs.

## Layout

```
backend/data/agents/<id>/
├── draft.json           the draft the editor autosaves, valid or not
├── versions/<n>.json    saved versions, numbered from 1
├── layout.json          node positions on the canvas (absent until first saved)
├── calls/<call id>.json one record per finished call
├── scenarios/<id>.json  the agent's test scenarios
└── runs/<run id>.json   every scenario run, with its results
```

- **Drafts and versions use the agent format** ([agent-format.md](agent-format.md)), so `AgentBuilder` loads them as they are.
- **A version is never rewritten.** `save_version` copies the current draft into the next number. Editing the draft afterwards doesn't change any version.
- **Layout is kept outside the versions.** Moving a card on the canvas doesn't change the agent, so it never shows up as a difference between versions. Positions are keyed by node name, plus `__start` and `__end` for the Start and End markers. A missing `layout.json` reads as `{}`.
- **Scenarios and runs live under the agent they test** ([scenarios.md](scenarios.md)). A scenario's id is its file name, so the file can't disagree with it. A run id is a time plus a random suffix, like a call id, and the run file is rewritten as the run progresses.
- **Calls live under the agent they ran**, because every reader asks for one agent's calls. A call id is the UTC time to the microsecond plus a random suffix, so file names sort by time. Each record also carries its own `id`.

## Ids

- **An agent's id is a slug of its name when created:** "Prosper Scheduler" becomes `prosper-scheduler`, and a second one `prosper-scheduler-2`. The id never changes, even if the agent is renamed.
- **Ids are lowercase letters, digits and dashes.** Any other id is treated as unknown, so a request can't point outside `backend/data/agents/`.
- **Unknown ids and versions raise** `UnknownAgentError`, `UnknownVersionError`, `UnknownScenarioError` and `UnknownRunError`, all `LookupError`s. Scenario ids follow the agent id rules.

## Writes

Every write goes to a temporary file in the target's folder, then `os.replace` renames it over the target. A reader never sees half a file. The temporary file must be in the same folder, because a rename is only atomic within one file system.

Writes are synchronous. Files are a few KB, so a write takes far less than an audio frame, even though bots share the server's event loop.

## Seed data

`backend/data/` is the live store, and git ignores it: autosave, Save and every call write there. The seed lives apart, in the committed `backend/seed/`, in the same layout. Today it holds `scheduler`: a draft and version 1, both copies of `backend/example_flow.json`, four scenarios, and no layout, so the editor lays it out automatically.

- **`seed_if_empty(data, seed)`** (`backend/storage/seed.py`) copies the seed into the data folder at startup, called by `bot.py`, only when the data folder holds no agents. An agent deleted by hand stays deleted.
- **To reset, or to pick up seeds added later,** stop the backend, delete `backend/data/`, and start it again.
- **Mocked calls go in the seed too,** under `backend/seed/agents/<id>/calls/`, where `CallLog` reads them once copied.
- **Tests never read `backend/data/`.** The `data` fixture in `backend/tests/conftest.py` builds the `scheduler` agent from `example_flow.json` in a temporary folder. `test_storage.py` checks the copy rule, and that every seeded agent validates and builds.

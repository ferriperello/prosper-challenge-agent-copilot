# The Copilot

The Agent Copilot changes an agent the way a coding agent changes code: small, exact edits by name, each validated, on a copy of the agent apart from your draft, and reviewed as a diff. Its code is in `backend/copilot/`.

## Edits

An edit is a pydantic model in `copilot/edits.py`; `apply(graph, edit)` returns a new graph and leaves the old one as it was. `Edit` is a union picked by the `op` field, so one tool call's arguments parse into the right edit, and its JSON schema is the Copilot's tool schema. Every edit model refuses fields it doesn't name (`extra="forbid"`), so a mistyped field is an error, not a silent no-op.

| `op` | Does |
|---|---|
| `write_graph` | Replaces the whole graph, to build an agent from nothing. Keeps the current `voice_id` and `model` when the new graph leaves them out. |
| `add_node` | Adds a node: `name`, `task_messages`, and optionally `role_message`, `edges`, `tools`, `end`. |
| `update_node` | Changes the fields given (`name`, `task_messages`, `role_message`, `tools`, `end`); a field left out stays. A new name follows into edge targets and `initial_node`, unless another node shares the old name. |
| `remove_node` | Removes a node and the edges into it, unless another node still has its name. |
| `add_edge` | Adds an edge (`function`, `description`, `target`, `properties`, `required`) to a node. |
| `update_edge` | Changes the fields given; `rename` gives the function a new name. |
| `remove_edge` | Removes an edge. |
| `update_agent` | Changes `name`, `persona`, `initial_node`, `voice_id` or `model`. |
| `edit_text` | Replaces a passage, `old` with `new`, that appears exactly once in one node's texts (every task message, the role message, each edge's condition and field descriptions), or in the persona when no node is given. |

- **Nodes and edges are addressed by name**, never by position: a node by its name, an edge by its node and function.
- **Task messages are typed**: a list of `{role, content}`, role `developer` by default, so a node with several messages is fully editable.
- **An edit refuses only what would break addressing**, with an `EditError` the Copilot can act on, and nothing changes: a node or edge that isn't there (the message lists those that are), a name already taken (node names; functions within a node, edges and tools together), a blank name, and `edit_text` found zero times or more than once (the message says where each match is).
- **Anything else applies**, such as an edge to a node not added yet or a node nothing reaches, and the validator reports it. An agent can be built one edit at a time.

## The working copy

`WorkingCopy` (`copilot/working_copy.py`) holds the graph the Copilot started from (`base`), the graph it's editing, and the renames between them.

- **`edit(edit)`** applies one edit and returns the validator's issues for the new graph, as a compiler would. A refused edit raises and changes nothing.
- **`diff()`** compares the graph with `base`.
- **It records renames as they apply** (`Renames`, in `copilot/diff.py`): each renamed node's and edge's current name, and the name it had in `base`. A chain `a → b → c` is kept as `c` from `a`; renaming back drops it; removing a renamed node or edge drops it; `write_graph` clears them all, since a new graph says nothing about which node became which.
- **`graph` and `renames` can be passed in**, to restore a working copy stored part-way through.

## The diff

`diff(before, after, renames)` returns a `GraphDiff`: the agent fields that changed, then node changes and edge changes, each `added`, `removed` or `changed`, with each changed field's `before` and `after`. Nodes come in `after`'s order, then the removed ones.

- **Nodes match by name, and edges by node and function, after undoing the renames.** A renamed node or edge is one `changed` entry with `renamed_from`, and the name isn't listed as a field.
- **A reference that only followed a rename isn't a change**: an edge's `target` or the agent's `initial_node`.
- **A new node that takes a renamed node's old name is `added`**, and an edge moved to it shows its `target` changed, even though the name reads the same.
- **Without `renames`**, a renamed node is one removed and one added.

## Tests

`backend/tests/test_copilot.py`, on the seeded scheduler: each edit and its refusals, a node with two task messages, the working copy's issues, the fix for calls that never reach `confirm` as one `edit_text` that changes one field, and the diff across renames.

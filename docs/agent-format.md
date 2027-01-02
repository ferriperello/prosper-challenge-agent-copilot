# Agent format

An agent is a JSON document describing a conversation as a graph. Each **node** is one step of the call. Each **edge** is a way out of a node, offered to the LLM as a tool: calling the tool moves the call to the edge's target node. A node can also list **tools**: functions that do work and return a result, while the call stays in the node. `backend/agent_builder/schema.py` defines the format, and `backend/agent_builder/builder.py` compiles it into Pipecat Flows nodes.

## Agent

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | Display name. |
| `initial_node` | yes | Name of the node where every call starts. |
| `nodes` | yes | The list of nodes. |
| `persona` | no | System instructions sent with every node, unless the node sets its own `role_message`. |
| `voice_id` | no | ElevenLabs voice. Defaults to `21m00Tcm4TlvDq8ikWAM`. |
| `model` | no | OpenAI model. Defaults to `gpt-4o`. |

## Node

| Field | Required | Meaning |
|---|---|---|
| `name` | yes | The node's id. Edges point to nodes by this name. |
| `task_messages` | no | What the LLM must do in this step, as messages such as `{"role": "developer", "content": "..."}`. |
| `role_message` | no | Replaces `persona` for this node only. |
| `edges` | no | The ways out of this node. |
| `tools` | no | Names of tools the LLM may call in this node, such as `"check_availability"`. Each must exist in the tool catalog ([tools.md](tools.md)). |
| `pre_actions`, `post_actions` | no | Pipecat Flows actions run before or after the node. |
| `end` | no | `true` ends the call after this node. It adds an `end_conversation` post-action, but only when `post_actions` is empty. |

## Edge

| Field | Required | Meaning |
|---|---|---|
| `function` | yes | The tool name the LLM calls to take this edge. |
| `description` | yes | When the LLM should call it. This is the edge's condition. |
| `target` | yes | Name of the node the call moves to. |
| `properties` | no | Values the LLM must pass when it calls the tool, as JSON-schema properties. |
| `required` | no | Which of those properties must be present. |

## How a call moves through the graph

- At each node the LLM sees the persona (or the node's `role_message`), the node's `task_messages`, and only that node's edges and tools as functions. It can't jump to a node that the current node has no edge to.
- When the LLM calls one of the node's tools, the tool runs, the LLM receives its result, and the call stays in the node.
- When the LLM calls an edge's tool, the handler stores the arguments in `flow_manager.state`, and the call moves to the target node.
- Nodes are compiled one at a time, when the call reaches them, not all at the start.

## Validation

`validate(data, tool_names)` in `backend/agent_builder/validation.py` takes an agent as a raw dict, and the names of the tools that exist, and returns every issue it finds, without raising. Each issue has a severity, a message, and the node and edge function it concerns, when it concerns one. A node without a usable name is named by its name as stored, or `""` when it has none, so the editor can still find its card; `node` is null only for an issue about the whole agent. Likewise an edge without a function is named by its function as stored, or `""` when it has none. `has_errors(issues)` says whether any issue is an error.

It runs in three stages:
1. **Shape:** the fields and container types that `AgentConfig.from_dict` needs. A required string field counts as missing when it's absent, not a string, or empty.
2. **Content:** what `from_dict` copies without reading, but OpenAI refuses only when a call starts. A task message needs a `role` (`system`, `developer`, `user` or `assistant`) and a text `content`, and each edge field needs a JSON schema object that says what it accepts (`type`, `enum`, `const`, `anyOf` or `oneOf`, with `type` one of JSON's types). This isn't a full JSON Schema check; it catches the usual mistake, such as `"string"` in place of `{"type": "string"}`. A container of the wrong type is a shape issue, so its items aren't checked here. The model name isn't checked, since a list of models would go out of date.
3. **Graph:** rules over the typed agent. They run only when the shape stage finds nothing, so while a field is missing, the list holds shape and content issues only. Content issues don't stop them: a bad field schema and an edge to a missing node are reported together.

**Errors** (an agent with any of these can't be built):
- a missing `name`, `initial_node` or `nodes` list; a node without `name`; an edge without `function`, `description` or `target`;
- a node or an edge that isn't an object; `edges` or `task_messages` that isn't a list, `properties` that isn't an object, `required` that isn't a list, `tools` that isn't a list of names;
- a task message without a valid `role` or a text `content`; an edge field whose schema isn't a JSON schema object;
- no nodes at all;
- `initial_node` naming no node;
- two nodes with the same name;
- an edge whose `target` names no node;
- two functions in one node with the same name, counting edge functions and tools together;
- a tool name that isn't in the tool catalog;
- a `function` that doesn't match `^[a-zA-Z0-9_-]{1,64}$`, the names OpenAI accepts for tools;
- a `required` entry missing from the edge's `properties`;
- a node with no edges that doesn't have `end: true`.

**Warnings** (reported, but the agent can still be built):
- a node that no path from `initial_node` reaches;
- no node with `end: true` reachable from `initial_node`.

**The builder refuses errors.** `AgentBuilder.from_dict(data, tools)` checks the shape and the content before reading the dict, and the constructor checks the graph against the tools it's given. Either raises `InvalidAgentError`, a subclass of `ValueError` whose `issues` holds every issue found.

## Traps

- **Unknown keys are ignored.** Each `from_dict` reads only the fields above. A misspelled optional key raises no error and has no effect.
- **`AgentConfig.from_dict` doesn't validate.** Called directly on a dict with a missing field, it raises `KeyError`. Go through `validate` or `AgentBuilder.from_dict` instead.
- **Collected values don't reach later prompts.** They're stored in `flow_manager.state`, but no node's prompt reads them. The LLM only remembers them from the conversation.

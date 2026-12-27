# Agent format

An agent is a JSON document describing a conversation as a graph. Each **node** is one step of the call. Each **edge** is a way out of a node, offered to the LLM as a tool: calling the tool moves the call to the edge's target node. `backend/agent_builder/schema.py` defines the format, and `backend/agent_builder/builder.py` compiles it into Pipecat Flows nodes.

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

- At each node the LLM sees the persona (or the node's `role_message`), the node's `task_messages`, and only that node's edges as tools. It can't jump to a node that the current node has no edge to.
- When the LLM calls an edge's tool, the handler stores the arguments in `flow_manager.state`, and the call moves to the target node.
- Nodes are compiled one at a time, when the call reaches them, not all at the start.

## Traps

- **Node names must be unique.** The builder looks nodes up through a dict keyed by name, so a duplicate silently replaces the earlier node.
- **Unknown keys are ignored.** Each `from_dict` reads only the fields above. A misspelled key raises no error and has no effect.
- **A missing required field raises `KeyError`**, from `from_dict`, before validation runs.
- **Validation is minimal today.** It checks that there is at least one node, that `initial_node` exists, and that every edge target exists. It stops at the first problem.
- **Collected values don't reach later prompts.** They're stored in `flow_manager.state`, but no node's prompt reads them. The LLM only remembers them from the conversation.

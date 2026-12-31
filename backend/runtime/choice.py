#
# Which graph a call runs, from the body the client sent to `POST /start`.
#
#   {"agent_id": "scheduler", "target": "draft"}   ->  the agent's draft
#   {"agent_id": "scheduler", "target": "latest"}  ->  its highest version
#   no body (Pipecat's /client page)               ->  scheduler, latest
#

from dataclasses import dataclass
from typing import Literal, Optional

from storage import AgentStore, UnknownVersionError

# The agent a call runs when the client names none.
DEFAULT_AGENT = "scheduler"


@dataclass(frozen=True)
class AgentChoice:
    """The graph one call runs, and where it came from."""

    agent_id: str
    # "proposal" is a Copilot proposal's graph, which only scenario runs test.
    target: Literal["draft", "latest", "proposal"]
    # The version number when `target` is "latest"; `None` otherwise.
    version: Optional[int]
    graph: dict


def choose_agent(store: AgentStore, body: Optional[dict]) -> AgentChoice:
    """Read the agent the body names, falling back to the default agent's latest version.

    Raises `UnknownAgentError` for an unknown id, and `UnknownVersionError` when
    "latest" is asked of an agent with no saved version.
    """
    # `body or {}` uses an empty dict when the body is None or empty.
    body = body or {}
    agent_id = body.get("agent_id", DEFAULT_AGENT)
    if body.get("target") == "draft":
        return AgentChoice(agent_id, "draft", None, store.get_draft(agent_id))

    versions = store.list_versions(agent_id)
    if not versions:
        raise UnknownVersionError(f"{agent_id} has no saved version")
    latest = versions[-1]
    return AgentChoice(agent_id, "latest", latest, store.get_version(agent_id, latest))

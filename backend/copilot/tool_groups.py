#
# The Copilot's tools, in groups by what they do: read the agent and its calls, edit
# the proposal, write and run scenarios, and propose. Each group depends only on the
# narrow interfaces it uses, and registers its tools with the registry in tools.py,
# which the round talks to.
#
# What the tools read of calls and flagged issues is redacted first (calls/redact.py):
# the Copilot sends them to its model, and needs the shape of a call, not who called.
#

from collections.abc import Awaitable, Callable, Collection, Mapping
from dataclasses import asdict
from typing import Any, Protocol

from pydantic import BaseModel, TypeAdapter

from agent_builder import AgentGraph, Issue, has_errors
from agent_builder.tool import Tool
from calls import funnel
from calls.redact import redact_record, redact_text
from runtime import AgentChoice
from scenarios import RUNS_PER_SCENARIO, Scenario, ScenarioResult, ScenarioRuns
from storage.agents import slug

from .conversation import Conversation
from .edits import (
    AddEdge,
    AddNode,
    Edit,
    EditText,
    RemoveEdge,
    RemoveNode,
    UpdateAgent,
    UpdateEdge,
    UpdateNode,
    WriteGraph,
)
from .events import EventType
from .proposal import ProposalHasErrors

# How a tool publishes to the round's live feed.
Publish = Callable[[EventType, dict[str, Any]], Awaitable[Any]]
# How a group adds one tool to the registry: name, description, JSON schema of the
# arguments, and the handler the call's arguments are passed to.
Register = Callable[[str, str, dict, Callable[..., Awaitable[Any]]], None]


class ToolError(Exception):
    """A tool call the Copilot got wrong; the message goes back to it as the result."""


# ---- the narrow interfaces, defined by the code that uses them -----------------------
# A `Protocol` needs no inheritance: any class with these methods fits, so the stores
# in `storage` stay as they are.


class Drafts(Protocol):
    def get_draft(self, agent_id: str) -> dict: ...


class Calls(Protocol):
    def list_calls(self, agent_id: str) -> list[dict]: ...
    def get_call(self, agent_id: str, call_id: str) -> dict: ...


class FlaggedIssues(Protocol):
    def list_feedback(self, agent_id: str) -> list[dict]: ...


class Scenarios(Protocol):
    def list_scenarios(self, agent_id: str) -> list[dict]: ...


def draft_of(drafts: Drafts, agent_id: str) -> AgentGraph:
    """The agent's draft, as the graph model the proposal and the validator take."""
    return AgentGraph.model_validate(drafts.get_draft(agent_id))


# ---- read -----------------------------------------------------------------------------


class ReadTools:
    """The agent's graph and the tool catalog, production calls, and flagged issues."""

    def __init__(
        self,
        agent_id: str,
        conversation: Conversation,
        drafts: Drafts,
        calls: Calls,
        flagged: FlaggedIssues,
        catalog: Mapping[str, Tool],
    ):
        self.agent_id = agent_id
        self.conversation = conversation
        self.drafts = drafts
        self.calls = calls
        self.flagged = flagged
        self.catalog = catalog

    def register(self, register: Register) -> None:
        none = _object({})
        register(
            "get_graph",
            "The agent's graph as it stands: the proposal's when there is one, else the draft; with its issues.",
            none,
            self.get_graph,
        )
        register(
            "list_tools",
            "The tool catalog: every tool a node can list in `tools`. Only developers can add tools.",
            none,
            self.list_tools,
        )
        register(
            "call_stats",
            "The funnel over production calls: calls per node, per step between nodes, where calls ended, "
            "how they ended, and each tool's result statuses. Counts every version unless `version` is given.",
            _object({"version": {"type": "integer"}}),
            self.call_stats,
        )
        register(
            "list_calls",
            "Production calls, newest first: id, when, version, nodes, how it ended, tools and their statuses.",
            _object({"limit": {"type": "integer", "description": "At most this many; default 20."}}),
            self.list_calls,
        )
        register(
            "read_call",
            "One call's transcript, with function calls in order. Personal data is redacted: names are "
            "[NAME_1]…, numbered per call, and phones, emails and dates of birth are hidden.",
            _object({"call_id": {"type": "string"}}, required=["call_id"]),
            self.read_call,
        )
        register(
            "list_feedback",
            "Issues flagged by the people who use the agent, oldest first, with the call each is about and "
            "whether an accepted proposal already addressed it. Personal data is redacted.",
            none,
            self.list_feedback,
        )

    async def get_graph(self) -> dict:
        proposal = self.conversation.proposal
        graph = proposal.graph if proposal else draft_of(self.drafts, self.agent_id)
        issues = graph.issues(self.catalog.keys())
        return {"of": "proposal" if proposal else "draft", "graph": _dump(graph), "issues": _issues(issues)}

    async def list_tools(self) -> list[dict]:
        return [
            {"name": t.name, "description": t.description, "properties": t.properties, "required": t.required}
            for t in self.catalog.values()
        ]

    async def call_stats(self, version: int | None = None) -> dict:
        return funnel(self.calls.list_calls(self.agent_id), version).model_dump()

    async def list_calls(self, limit: int = 20) -> list[dict]:
        records = self.calls.list_calls(self.agent_id)
        newest = sorted(records, key=lambda r: r.get("started_at", ""), reverse=True)[:limit]
        # No free text here, so nothing to redact: only the shape of each call.
        return [
            {
                "id": r.get("id"),
                "started_at": r.get("started_at"),
                "target": r.get("target"),
                "version": r.get("version"),
                "nodes": r.get("nodes", []),
                "ended_by": r.get("ended_by"),
                "tools": [
                    {"tool": c.get("tool"), "status": (c.get("result") or {}).get("status", "returned")}
                    for c in r.get("tool_calls", [])
                ],
            }
            for r in newest
        ]

    async def read_call(self, call_id: str) -> dict:
        record = redact_record(self.calls.get_call(self.agent_id, call_id))
        keys = ("id", "started_at", "target", "version", "nodes", "ended_by", "transcript")
        return {k: record.get(k) for k in keys}

    async def list_feedback(self) -> list[dict]:
        return [{**issue, "text": redact_text(issue["text"])} for issue in self.flagged.list_feedback(self.agent_id)]


# ---- edit -----------------------------------------------------------------------------

# Each edit is one tool, named by its `op`.
EDIT_MODELS: list[type[BaseModel]] = [
    WriteGraph,
    AddNode,
    UpdateNode,
    RemoveNode,
    AddEdge,
    UpdateEdge,
    RemoveEdge,
    UpdateAgent,
    EditText,
]
# Parses one tool call's arguments into the right edit model, picked by `op`.
EDIT = TypeAdapter(Edit)


class EditTools:
    """One tool per edit op; each applies to the proposal, opened from the draft on the first change."""

    def __init__(
        self,
        agent_id: str,
        conversation: Conversation,
        drafts: Drafts,
        tool_names: Collection[str],
        publish: Publish,
    ):
        self.agent_id = agent_id
        self.conversation = conversation
        self.drafts = drafts
        self.tool_names = tool_names
        self.publish = publish

    def register(self, register: Register) -> None:
        for model in EDIT_MODELS:
            schema = _inline(model.model_json_schema())
            schema["properties"].pop("op", None)
            op = model.model_fields["op"].default
            description = (model.__doc__ or op.replace("_", " ")).strip()
            register(
                op,
                f"{description} Applies to the proposal (created from the draft on the first change) and "
                "returns the graph's issues after it.",
                schema,
                self._handler(op),
            )

    def _handler(self, op: str) -> Callable[..., Awaitable[dict]]:
        async def handler(**arguments: Any) -> dict:
            edit = EDIT.validate_python({"op": op, **arguments})
            proposal = self.conversation.open_proposal(draft_of(self.drafts, self.agent_id))
            issues = proposal.edit(edit, self.tool_names)
            changes = proposal.diff().model_dump(exclude_defaults=True)
            await self.publish("edit", {"diff": changes, "issues": _issues(issues)})
            return {"applied": op, "issues": _issues(issues)}

        return handler


# ---- scenarios ------------------------------------------------------------------------


class ScenarioTools:
    """List, write and run scenarios; written ones are part of the proposal until it's accepted."""

    def __init__(
        self,
        agent_id: str,
        conversation: Conversation,
        drafts: Drafts,
        scenarios: Scenarios,
        runs: ScenarioRuns,
        tool_names: Collection[str],
        publish: Publish,
    ):
        self.agent_id = agent_id
        self.conversation = conversation
        self.drafts = drafts
        self.scenarios = scenarios
        self.runs = runs
        self.tool_names = tool_names
        self.publish = publish

    def register(self, register: Register) -> None:
        register(
            "list_scenarios",
            "The agent's scenarios and the ones you wrote in the proposal, with the proposal's latest results.",
            _object({}),
            self.list_scenarios,
        )
        scenario = _inline(Scenario.model_json_schema())
        scenario["properties"].pop("id", None)
        scenario["required"] = [r for r in scenario.get("required", []) if r != "id"]
        register(
            "write_scenario",
            "Add a scenario to the proposal, or replace the one with the same name: a made-up caller with a "
            "persona and a goal, a calendar, and expectations. Prefer `check` expectations (node, tool, "
            "ended_by) for what a call record shows, and a `rule` for what only the transcript shows. "
            "Saved to the agent only when the user accepts the proposal.",
            scenario,
            self.write_scenario,
        )
        register(
            "run_scenarios",
            f"Run scenarios, each {RUNS_PER_SCENARIO} times at once as text calls with a simulated caller, "
            "on the proposal's graph or the draft's. A scenario passes when every run passes. Runs every "
            "scenario unless `ids` are given. Refused while the graph has errors.",
            _object(
                {
                    "on": {"type": "string", "enum": ["proposal", "draft"], "description": "Default: proposal."},
                    "ids": {"type": "array", "items": {"type": "string"}},
                }
            ),
            self.run_scenarios,
        )

    async def list_scenarios(self) -> list[dict]:
        proposal = self.conversation.proposal
        stored = [{**s, "source": "agent"} for s in self.scenarios.list_scenarios(self.agent_id)]
        written = [{**s, "source": "proposal"} for s in (proposal.scenarios if proposal else [])]
        results = proposal.results if proposal else {}
        return [{**s, "last_result": results.get(s["id"])} for s in [*stored, *written]]

    async def write_scenario(self, **fields: Any) -> dict:
        proposal = self.conversation.open_proposal(draft_of(self.drafts, self.agent_id))
        existing = next((s for s in proposal.scenarios if s["name"] == fields.get("name")), None)
        scenario_id = existing["id"] if existing else self._new_scenario_id(fields.get("name", ""))
        scenario = Scenario.model_validate({**fields, "id": scenario_id})
        proposal.put_scenario(scenario.model_dump(mode="json", exclude_defaults=True))
        return {"written": scenario_id}

    def _new_scenario_id(self, name: str) -> str:
        taken = {s["id"] for s in self.scenarios.list_scenarios(self.agent_id)}
        if self.conversation.proposal:
            taken |= {s["id"] for s in self.conversation.proposal.scenarios}
        base = slug(name) or "scenario"
        scenario_id, number = base, 1
        while scenario_id in taken:
            number += 1
            scenario_id = f"{base}-{number}"
        return scenario_id

    async def run_scenarios(self, on: str = "proposal", ids: list[str] | None = None) -> dict:
        proposal = self.conversation.proposal
        if on == "proposal" and proposal is None:
            raise ToolError("There is no proposal yet: edit the graph or write a scenario first, or run on the draft.")
        graph = proposal.graph if on == "proposal" and proposal else draft_of(self.drafts, self.agent_id)
        issues = graph.issues(self.tool_names)
        if has_errors(issues):
            return {"error": "The graph has errors, so no call can run.", "issues": _issues(issues)}

        every = [*self.scenarios.list_scenarios(self.agent_id), *(proposal.scenarios if proposal else [])]
        chosen = [Scenario.model_validate(s) for s in every if ids is None or s["id"] in ids]
        if not chosen:
            raise ToolError(f"No scenario matches {ids}.")
        target = "proposal" if on == "proposal" else "draft"
        choice = AgentChoice(self.agent_id, target, None, _dump(graph))
        # Stored like a run from the Scenarios tab, so the editor can open it by id.
        run = self.runs.create(choice, chosen)

        async def progress(scenario: Scenario, progress: dict) -> None:
            await self.publish(
                "scenario_progress",
                {"run_id": run["id"], "scenario_id": scenario.id, "done": progress["done"], "of": progress["of"]},
            )

        # A run that breaks is stored as "error", and the error comes back here; the
        # registry turns it into this tool's result.
        results = await self.runs.execute(choice, run, chosen, progress)
        summaries = [_summarise(r) for r in results]
        if on == "proposal" and proposal is not None:
            # Each with the stored run it came from, so the review can open it.
            proposal.record_results(summaries, run["id"])
        return {"on": on, "run_id": run["id"], "results": summaries}


# ---- propose --------------------------------------------------------------------------


class ProposeTools:
    """Offer the proposal for review, naming the flagged issues it fixes."""

    def __init__(
        self,
        agent_id: str,
        conversation: Conversation,
        flagged: FlaggedIssues,
        tool_names: Collection[str],
        publish: Publish,
    ):
        self.agent_id = agent_id
        self.conversation = conversation
        self.flagged = flagged
        self.tool_names = tool_names
        self.publish = publish

    def register(self, register: Register) -> None:
        register(
            "propose",
            "Offer the proposal for review once its scenarios pass. `summary`: what was wrong, the evidence, "
            "what you changed, the scenario results, anything you couldn't build, and the 'For the developers' "
            "note for each missing tool. `addresses`: ids of "
            "the flagged issues it fixes.",
            _object(
                {"summary": {"type": "string"}, "addresses": {"type": "array", "items": {"type": "string"}}},
                required=["summary"],
            ),
            self.propose,
        )

    async def propose(self, summary: str, addresses: list[str] | None = None) -> dict:
        proposal = self.conversation.proposal
        if proposal is None:
            raise ToolError("There is no proposal: make a change first.")
        known = {issue["id"] for issue in self.flagged.list_feedback(self.agent_id)}
        unknown = [i for i in addresses or [] if i not in known]
        if unknown:
            raise ToolError(f"Unknown flagged issues: {unknown}. Known: {sorted(known)}.")
        try:
            proposal.mark_ready(summary, addresses or [], self.tool_names)
        except ProposalHasErrors as refused:
            error = "The proposal has errors, so it can't be proposed: fix them first."
            return {"error": error, "issues": _issues(refused.issues)}
        changes = proposal.diff().model_dump(exclude_defaults=True)
        await self.publish("proposal_ready", {"summary": summary, "diff": changes})
        return {"proposed": True}


# ---- helpers, for the groups and for a tool pasted into the registry ------------------


def _object(properties: dict, required: list[str] | None = None) -> dict:
    """A JSON schema for a tool's arguments: an object with these properties and no others."""
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


def _dump(graph: AgentGraph) -> dict:
    return graph.model_dump(exclude_none=True)


def _issues(issues: list[Issue]) -> list[dict]:
    # `asdict` turns each Issue dataclass into a dict, dropping fields that are None.
    return [{k: v for k, v in asdict(i).items() if v is not None} for i in issues]


def _inline(schema: dict) -> dict:
    """The schema with every `$ref` replaced by its definition, so no `$defs` are needed."""
    definitions = schema.pop("$defs", {})

    def resolve(node: Any) -> Any:
        if isinstance(node, dict):
            if "$ref" in node:
                return resolve(definitions[node["$ref"].split("/")[-1]])
            return {k: resolve(v) for k, v in node.items()}
        if isinstance(node, list):
            return [resolve(n) for n in node]
        return node

    return resolve(schema)


def _summarise(result: ScenarioResult) -> dict:
    """A scenario result, short enough for the Copilot's context: the score, each failure once, one failed transcript."""
    runs = result.runs
    passed = sum(1 for r in runs if r.outcome == "passed")
    failures: list[dict] = []
    for run in runs:
        for verdict in run.verdicts:
            if not verdict.passed:
                failure = {"expectation": verdict.expectation.description, "reason": verdict.reason}
                if verdict.quote:
                    failure["quote"] = verdict.quote
                if failure not in failures:
                    failures.append(failure)
    summary: dict[str, Any] = {
        "id": result.scenario.id,
        "name": result.scenario.name,
        "score": f"{passed}/{len(runs)}",
        "passed": passed == len(runs),
    }
    if failures:
        summary["failures"] = failures
    errors = [r.error for r in runs if r.outcome == "error" and r.error]
    if errors:
        summary["errors"] = errors
    failed = next((r for r in runs if r.outcome == "failed" and r.record), None)
    if failed:
        # The scenario's caller is made up, so its transcript has nothing to redact.
        summary["failed_transcript"] = failed.record.model_dump(mode="json")["transcript"]
    return summary

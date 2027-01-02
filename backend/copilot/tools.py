#
# The tools the Copilot calls in a round: read the agent and its calls, edit the
# proposal, write and run scenarios, and propose. It never touches backend code,
# so it can't create a tool for the agent: it reads the catalog, and says what's
# missing.
#
# What it reads of calls and flagged issues is redacted first (calls/redact.py):
# it sends them to its model, and needs the shape of a call, not who called.
#

import asyncio
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any

from loguru import logger
from pydantic import BaseModel, TypeAdapter, ValidationError

from agent_builder import has_errors
from agent_builder.tool import Tool
from api.models import AgentGraph
from calls import funnel
from calls.redact import redact_record, redact_text
from runtime import AgentChoice
from scenarios import RUNS_PER_SCENARIO, Scenario, ScenarioRunner
from storage import AgentStore, CallLog, FeedbackStore, ScenarioStore
from storage.agents import slug

from .conversation import Conversation, Proposal
from .edits import (
    AddEdge,
    AddNode,
    Edit,
    EditError,
    EditText,
    RemoveEdge,
    RemoveNode,
    UpdateAgent,
    UpdateEdge,
    UpdateNode,
    WriteGraph,
)
from .events import EventType
from .working_copy import WorkingCopy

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
EDIT = TypeAdapter(Edit)


@dataclass
class CopilotDeps:
    """What the tools read and run: the stores, the scenario runner and the tool catalog."""

    agents: AgentStore
    calls: CallLog
    feedback: FeedbackStore
    scenarios: ScenarioStore
    runner: ScenarioRunner
    catalog: Mapping[str, Tool]


# How a tool publishes to the round's live feed.
Publish = Callable[[EventType, dict[str, Any]], Awaitable[Any]]


class ToolError(Exception):
    """A tool call the Copilot got wrong; the message goes back to it as the result."""


class CopilotTools:
    """Every tool the Copilot has in one round: their schemas for the model, and a dispatcher."""

    def __init__(self, agent_id: str, conversation: Conversation, deps: CopilotDeps, publish: Publish):
        self.agent_id = agent_id
        self.conversation = conversation
        self.deps = deps
        self.publish = publish
        # name -> (description, JSON schema of the arguments, handler)
        self._tools: dict[str, tuple[str, dict, Callable[..., Awaitable[Any]]]] = {}
        self._register_reads()
        self._register_edits()
        self._register_scenarios()

    # ---- the model's view ---------------------------------------------------------

    def schemas(self) -> list[dict[str, Any]]:
        """The tools as the Responses API takes them."""
        return [
            {"type": "function", "name": name, "description": description, "parameters": parameters, "strict": False}
            for name, (description, parameters, _) in self._tools.items()
        ]

    async def call(self, name: str, arguments: dict[str, Any]) -> Any:
        """Run one tool call; a mistake comes back as `{"error": ...}`, for the Copilot to fix."""
        if name not in self._tools:
            return {"error": f"There is no tool named '{name}'."}
        _, _, handler = self._tools[name]
        try:
            return await handler(**arguments)
        # A wrong argument name or shape, an edit that can't apply, an unknown id.
        except (ToolError, EditError, ValidationError, LookupError, TypeError) as error:
            return {"error": str(error) or type(error).__name__}
        # Anything else is our failure, such as a storage error. It still comes back as a
        # result: a tool call with no output would make OpenAI refuse every later round.
        except Exception as error:
            logger.exception(f"Copilot tool {name} failed")
            return {"error": f"The tool failed: {error or type(error).__name__}"}

    def _register(self, name: str, description: str, parameters: dict, handler: Callable[..., Awaitable[Any]]):
        self._tools[name] = (description, parameters, handler)

    # ---- read -------------------------------------------------------------------

    def _register_reads(self) -> None:
        none = _object({})
        self._register(
            "get_graph",
            "The agent's graph as it stands: the proposal's when there is one, else the draft; with its issues.",
            none,
            self.get_graph,
        )
        self._register(
            "list_tools",
            "The tool catalog: every tool a node can list in `tools`. Only developers can add tools.",
            none,
            self.list_tools,
        )
        self._register(
            "call_stats",
            "The funnel over production calls: calls per node, per step between nodes, where calls ended, "
            "how they ended, and each tool's result statuses. Counts every version unless `version` is given.",
            _object({"version": {"type": "integer"}}),
            self.call_stats,
        )
        self._register(
            "list_calls",
            "Production calls, newest first: id, when, version, nodes, how it ended, tools and their statuses.",
            _object({"limit": {"type": "integer", "description": "At most this many; default 20."}}),
            self.list_calls,
        )
        self._register(
            "read_call",
            "One call's transcript, with function calls in order. Personal data is redacted: names are "
            "[NAME_1]…, numbered per call, and phones, emails and dates of birth are hidden.",
            _object({"call_id": {"type": "string"}}, required=["call_id"]),
            self.read_call,
        )
        self._register(
            "list_feedback",
            "Issues flagged by the people who use the agent, oldest first, with the call each is about and "
            "whether an accepted proposal already addressed it. Personal data is redacted.",
            none,
            self.list_feedback,
        )

    async def get_graph(self) -> dict:
        proposal = self.conversation.proposal
        if proposal:
            copy = self._working_copy(proposal)
            return {"of": "proposal", "graph": _dump(proposal.graph), "issues": _issues(copy.issues())}
        graph = AgentGraph.model_validate(self.deps.agents.get_draft(self.agent_id))
        copy = WorkingCopy(graph, self.deps.catalog.keys())
        return {"of": "draft", "graph": _dump(graph), "issues": _issues(copy.issues())}

    async def list_tools(self) -> list[dict]:
        return [
            {"name": t.name, "description": t.description, "properties": t.properties, "required": t.required}
            for t in self.deps.catalog.values()
        ]

    async def call_stats(self, version: int | None = None) -> dict:
        return funnel(self.deps.calls.list_calls(self.agent_id), version).model_dump()

    async def list_calls(self, limit: int = 20) -> list[dict]:
        records = self.deps.calls.list_calls(self.agent_id)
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
        record = redact_record(self.deps.calls.get_call(self.agent_id, call_id))
        keys = ("id", "started_at", "target", "version", "nodes", "ended_by", "transcript")
        return {k: record.get(k) for k in keys}

    async def list_feedback(self) -> list[dict]:
        return [
            {**issue, "text": redact_text(issue["text"])} for issue in self.deps.feedback.list_feedback(self.agent_id)
        ]

    # ---- edit -------------------------------------------------------------------

    def _register_edits(self) -> None:
        for model in EDIT_MODELS:
            schema = _inline(model.model_json_schema())
            schema["properties"].pop("op", None)
            op = model.model_fields["op"].default
            description = (model.__doc__ or op.replace("_", " ")).strip()
            self._register(
                op,
                f"{description} Applies to the proposal (created from the draft on the first change) and "
                "returns the graph's issues after it.",
                schema,
                self._edit_handler(op),
            )

    def _edit_handler(self, op: str):
        async def handler(**arguments: Any) -> dict:
            edit = EDIT.validate_python({"op": op, **arguments})
            proposal = self._proposal()
            copy = self._working_copy(proposal)
            issues = copy.edit(edit)
            proposal.change_graph(copy.graph)
            changes = copy.diff().model_dump(exclude_defaults=True)
            await self.publish("edit", {"diff": changes, "issues": _issues(issues)})
            return {"applied": op, "issues": _issues(issues)}

        return handler

    def _proposal(self) -> Proposal:
        """The open proposal, created from the draft on the round's first change."""
        if self.conversation.proposal is None:
            draft = AgentGraph.model_validate(self.deps.agents.get_draft(self.agent_id))
            self.conversation.proposal = Proposal(base=draft, graph=draft.model_copy(deep=True))
        return self.conversation.proposal

    def _working_copy(self, proposal: Proposal) -> WorkingCopy:
        # The working copy changes `proposal.renames` in place, so renames carry across rounds.
        return WorkingCopy(proposal.base, self.deps.catalog.keys(), proposal.graph, proposal.renames)

    # ---- scenarios and the proposal ---------------------------------------------

    def _register_scenarios(self) -> None:
        self._register(
            "list_scenarios",
            "The agent's scenarios and the ones you wrote in the proposal, with the proposal's latest results.",
            _object({}),
            self.list_scenarios,
        )
        scenario = _inline(Scenario.model_json_schema())
        scenario["properties"].pop("id", None)
        scenario["required"] = [r for r in scenario.get("required", []) if r != "id"]
        self._register(
            "write_scenario",
            "Add a scenario to the proposal, or replace the one with the same name: a made-up caller with a "
            "persona and a goal, a calendar, and expectations. Prefer `check` expectations (node, tool, "
            "ended_by) for what a call record shows, and a `rule` for what only the transcript shows. "
            "Saved to the agent only when the user accepts the proposal.",
            scenario,
            self.write_scenario,
        )
        self._register(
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
        self._register(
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

    async def list_scenarios(self) -> list[dict]:
        proposal = self.conversation.proposal
        stored = [{**s, "source": "agent"} for s in self.deps.scenarios.list_scenarios(self.agent_id)]
        written = [{**s, "source": "proposal"} for s in (proposal.scenarios if proposal else [])]
        results = proposal.results if proposal else {}
        return [{**s, "last_result": results.get(s["id"])} for s in [*stored, *written]]

    async def write_scenario(self, **fields: Any) -> dict:
        proposal = self._proposal()
        existing = next((s for s in proposal.scenarios if s["name"] == fields.get("name")), None)
        scenario_id = existing["id"] if existing else self._new_scenario_id(fields.get("name", ""))
        scenario = Scenario.model_validate({**fields, "id": scenario_id})
        proposal.put_scenario(scenario.model_dump(mode="json", exclude_defaults=True))
        return {"written": scenario_id}

    def _new_scenario_id(self, name: str) -> str:
        taken = {s["id"] for s in self.deps.scenarios.list_scenarios(self.agent_id)}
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
        graph = proposal.graph if on == "proposal" else AgentGraph.model_validate(self.deps.agents.get_draft(self.agent_id))
        issues = WorkingCopy(graph, self.deps.catalog.keys()).issues()
        if has_errors(issues):
            return {"error": "The graph has errors, so no call can run.", "issues": _issues(issues)}

        every = [*self.deps.scenarios.list_scenarios(self.agent_id), *(proposal.scenarios if proposal else [])]
        chosen = [Scenario.model_validate(s) for s in every if ids is None or s["id"] in ids]
        if not chosen:
            raise ToolError(f"No scenario matches {ids}.")
        target = "proposal" if on == "proposal" else "draft"
        choice = AgentChoice(self.agent_id, target, None, _dump(graph))
        # Stored like a run from the Scenarios tab, so the editor can open it by id.
        run = {
            "target": target,
            "graph": _dump(graph),
            "started_at": _now(),
            "status": "running",
            "progress": [{"scenario_id": s.id, "name": s.name, "done": 0, "of": RUNS_PER_SCENARIO} for s in chosen],
            "results": [],
        }
        run["id"] = self.deps.scenarios.create_run(self.agent_id, run)

        async def one(index: int, scenario: Scenario):
            async def run_done():
                progress = run["progress"][index]
                progress["done"] += 1
                self.deps.scenarios.save_run(self.agent_id, run)
                await self.publish(
                    "scenario_progress",
                    {"run_id": run["id"], "scenario_id": scenario.id, "done": progress["done"], "of": progress["of"]},
                )

            return await self.deps.runner.run(scenario, choice, run_done)

        try:
            results = await asyncio.gather(*(one(i, s) for i, s in enumerate(chosen)))
        # The stored run shows the failure instead of staying "running"; the round then
        # sees the error as this tool's result.
        except Exception as error:
            run.update(status="error", error=str(error), ended_at=_now())
            self.deps.scenarios.save_run(self.agent_id, run)
            raise
        run.update(status="done", results=[r.model_dump(mode="json") for r in results], ended_at=_now())
        self.deps.scenarios.save_run(self.agent_id, run)

        summaries = [_summarise(r) for r in results]
        if on == "proposal" and proposal is not None:
            # Each with the stored run it came from, so the review can open it.
            for summary in summaries:
                proposal.results[summary["id"]] = {**summary, "run_id": run["id"]}
        return {"on": on, "run_id": run["id"], "results": summaries}

    async def propose(self, summary: str, addresses: list[str] | None = None) -> dict:
        proposal = self.conversation.proposal
        if proposal is None:
            raise ToolError("There is no proposal: make a change first.")
        known = {issue["id"] for issue in self.deps.feedback.list_feedback(self.agent_id)}
        unknown = [i for i in addresses or [] if i not in known]
        if unknown:
            raise ToolError(f"Unknown flagged issues: {unknown}. Known: {sorted(known)}.")
        copy = self._working_copy(proposal)
        issues = copy.issues()
        if has_errors(issues):
            return {"error": "The proposal has errors, so it can't be proposed: fix them first.", "issues": _issues(issues)}
        proposal.summary = summary
        proposal.addresses = addresses or []
        changes = copy.diff().model_dump(exclude_defaults=True)
        await self.publish("proposal_ready", {"summary": summary, "diff": changes})
        return {"proposed": True}


# ---- helpers ------------------------------------------------------------------------


def _object(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or [], "additionalProperties": False}


def _dump(graph: AgentGraph) -> dict:
    return graph.model_dump(exclude_none=True)


def _issues(issues) -> list[dict]:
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


def _summarise(result) -> dict:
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


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

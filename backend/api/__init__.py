"""The editor's HTTP API: agents, drafts, versions, validation, tools, scenarios, calls, flagged issues and the Copilot.

The Copilot's routes are imported from `api.copilot_routes` itself: the Copilot reads the
graph models in `api.models`, so importing its routes here would import it in a circle.
"""

from .call_routes import create_call_router
from .routes import create_router
from .scenario_routes import create_scenario_router

__all__ = ["create_call_router", "create_router", "create_scenario_router"]

"""The Agent Copilot: its rounds, tools and proposals, and the small, exact,
validated edits and the diff it reviews them by."""

from .diff import EdgeChange, FieldChange, GraphDiff, NodeChange, Renames, diff
from .edits import Edit, EditError, apply
from .events import RoundFeed
from .proposal import Proposal, ProposalHasErrors
from .service import CopilotService, DraftChanged, NoProposal, RoundRunning
from .tools import CopilotDeps

__all__ = [
    "CopilotDeps",
    "CopilotService",
    "DraftChanged",
    "NoProposal",
    "RoundFeed",
    "RoundRunning",
    "Edit",
    "EditError",
    "apply",
    "Proposal",
    "ProposalHasErrors",
    "GraphDiff",
    "NodeChange",
    "EdgeChange",
    "FieldChange",
    "Renames",
    "diff",
]

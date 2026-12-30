# An agent's production data beyond the raw records: the funnel, counted by code from
# its calls, and the issues people flagged about it.

from .feedback import FlaggedIssue
from .funnel import Funnel, funnel

__all__ = ["FlaggedIssue", "Funnel", "funnel"]

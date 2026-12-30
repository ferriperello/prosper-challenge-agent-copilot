#
# Response bodies of the call routes. A full call is a `CallRecord` (runtime/record.py);
# the funnel and flagged issues reuse the models in `calls/`.
#

from typing import Literal, Optional

from pydantic import BaseModel


class CallSummary(BaseModel):
    """One call in a list: enough to pick it, without its transcript."""

    id: str
    started_at: str
    ended_at: str
    target: Literal["draft", "latest"]
    version: Optional[int] = None
    ended_by: Optional[Literal["agent", "caller", "turn_limit"]] = None
    # The node the call ended in; none if it never entered one.
    last_node: Optional[str] = None
    # Turns spoken by the caller and the agent, function calls left out.
    turns: int
    source: Optional[str] = None

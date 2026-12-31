#
# A flagged issue: something a person who uses the agent reported about it, like a
# support ticket. Stored by FeedbackStore (storage/feedback.py); read by the API and
# the Copilot.
#

from typing import Optional

from pydantic import BaseModel


class Addressed(BaseModel):
    """Written when you accept a Copilot proposal that names the issue as one it fixes."""

    at: str
    # The Copilot conversation the proposal came from.
    conversation: str
    summary: str


class FlaggedIssue(BaseModel):
    """One report about an agent, in the reporter's words."""

    # The file name it's stored under.
    id: str
    # Who reported it, as a role, such as "Front desk, Prosper Clinic".
    author: str
    # When, as ISO 8601 in UTC.
    created_at: str
    text: str
    # The call it's about, when it's about one.
    call_id: Optional[str] = None
    # Set once an accepted proposal fixed it in the draft; callers get the fix on Save version.
    addressed: Optional[Addressed] = None

#
# One way for every route to answer an unknown id: a 404 that names it.
#

# `contextmanager` turns a generator into something usable in a `with` block: the code
# before `yield` runs on entry, and an exception raised inside the block comes out at
# the `yield`.
from contextlib import contextmanager

from fastapi import HTTPException

from storage import UnknownAgentError, UnknownCallError, UnknownRunError, UnknownScenarioError


@contextmanager
def not_found():
    """Turn an unknown agent, call, scenario or run id into a 404 response."""
    try:
        yield
    except UnknownAgentError as error:
        # `raise ... from error` keeps the original exception attached, for logs.
        raise HTTPException(404, f"No agent '{error}'.") from error
    except (UnknownCallError, UnknownScenarioError, UnknownRunError) as error:
        raise HTTPException(404, f"Not found: {error}") from error

#
# Tool: a function the LLM can call that does work and returns a result,
# without moving the call to another node. The builder turns each tool a node
# lists into a Pipecat Flows function; the tool itself knows nothing of Pipecat.
#

from dataclasses import dataclass, field
from typing import Callable


@dataclass(frozen=True)
class Tool:
    """A callable the LLM sees by name, with JSON-schema parameters."""

    name: str
    description: str
    # Takes the arguments the LLM passed and returns the result the LLM receives.
    run: Callable[[dict], dict]
    # `field(default_factory=dict)` gives each instance its own empty dict;
    # a plain `= {}` default would be one dict shared by every instance.
    properties: dict = field(default_factory=dict)
    required: list = field(default_factory=list)

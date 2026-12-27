#
# The seed: agents (and, later, mocked calls) committed in `backend/seed/`, in the same
# layout as the data folder. The data folder is the live store, ignored by git, and starts
# as a copy of the seed.
#

# `shutil` copies and removes whole folders.
import shutil
from pathlib import Path

from .agents import AgentStore


def seed_if_empty(data: Path, seed: Path) -> None:
    """Copy the seed into `data` when it holds no agents yet."""
    # Only into a data folder with no agents, so an agent deleted by hand stays deleted.
    # To pick up seeds added later, delete the data folder and start again.
    if AgentStore(data).list_agents():
        return
    # `dirs_exist_ok=True` lets the copy go into a folder that already exists,
    # such as a data folder that holds only call records.
    shutil.copytree(seed, data, dirs_exist_ok=True)

#
# Reading and writing JSON files so that a reader never sees half a file.
#

import json

# `os` gives access to operating-system functions; `os.replace` renames a file,
# replacing the target in one step.
import os

# `tempfile` creates temporary files with unique names.
import tempfile
# `re` is the standard regular-expression module.
import re
from pathlib import Path

# An id that names a file, such as a call or run id: ASCII letters, digits and dashes
# only, so a request can't point outside its folder.
RECORD_ID = re.compile(r"[A-Za-z0-9-]+")


def read_json(path: Path) -> dict:
    """Parse a JSON file."""
    return json.loads(path.read_text())


def write_json(path: Path, data: dict) -> None:
    """Write `data` to a temporary file next to `path`, then rename it over `path`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # The temporary file sits in the same folder, because a rename is only
    # atomic within one file system. `mkstemp` returns an open file descriptor
    # (a low-level handle) and the file's path.
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        # `with` closes the file when the block ends, even if it raises.
        with os.fdopen(descriptor, "w") as file:
            json.dump(data, file, indent=2, ensure_ascii=False)
            file.write("\n")
        os.replace(temporary, path)
    # `BaseException` catches everything, including Ctrl+C; `raise` re-raises it after cleanup.
    except BaseException:
        Path(temporary).unlink(missing_ok=True)
        raise

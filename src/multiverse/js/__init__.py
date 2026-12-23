"""Prewritten JavaScript, one function per file.

The files are sent to the browser unchanged. Arguments always travel
separately as data and are never inserted into the code.
"""

from functools import cache
from importlib.resources import files


@cache
def load(name: str) -> str:
    source = files(__name__).joinpath(f"{name}.js").read_text("utf-8")
    # The protocol expects the text to begin with the function itself.
    lines = source.splitlines()
    while lines and lines[0].startswith("//"):
        lines.pop(0)
    return "\n".join(lines)

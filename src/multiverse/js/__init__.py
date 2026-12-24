from functools import cache
from importlib.resources import files


@cache
def load(name: str) -> str:
    source = files(__name__).joinpath(f"{name}.js").read_text("utf-8")
    lines = source.splitlines()
    while lines and lines[0].startswith("//"):
        lines.pop(0)
    return "\n".join(lines)

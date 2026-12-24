from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel, ConfigDict

from multiverse.errors import ToolError
from multiverse.safety import ApprovalRequest

if TYPE_CHECKING:
    from multiverse.tools.context import ToolContext


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


@dataclass(frozen=True)
class ToolFailure:
    code: str
    message: str


@dataclass(frozen=True)
class ToolResult:
    success: bool
    method_used: str
    result: dict[str, Any] | None
    error: ToolFailure | None
    duration: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    arguments: type[Arguments]
    run: Callable[[ToolContext, Any], Awaitable[dict[str, Any]]]
    check: Callable[[ToolContext, Any], Awaitable[ApprovalRequest | None]] | None = None
    fallback: Callable[[ToolContext, Any, ToolError, bool], Awaitable[dict[str, Any]]] | None = None
    fallback_codes: frozenset[str] = frozenset()

    def schema(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": _without_titles(self.arguments.model_json_schema()),
            },
        }


def _without_titles(schema: dict[str, Any]) -> dict[str, Any]:
    cleaned = {key: value for key, value in schema.items() if key not in ("title", "description")}
    cleaned["properties"] = {
        name: {key: value for key, value in details.items() if key != "title"}
        for name, details in schema.get("properties", {}).items()
    }
    return cleaned

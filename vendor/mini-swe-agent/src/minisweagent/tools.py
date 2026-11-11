"""The local tool protocol: schemas and execution validation share these models."""

from dataclasses import dataclass
from collections.abc import Callable

from pydantic import BaseModel, ConfigDict, Field


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Bash(Arguments):
    """Run a synchronous noninteractive Bash command with pipefail. Run checks separately."""

    command: str = Field(min_length=1)
    timeout: float = Field(default=300, gt=0)


class Read(Arguments):
    """Read UTF-8 source lines and their SHA-256, or view a PNG/JPEG/WebP/GIF image (up to 5 MiB)."""

    path: str = Field(min_length=1)
    offset: int = Field(default=1, ge=1, description="First line, one-based")
    limit: int = Field(default=200, ge=1, le=2000)


class Write(Arguments):
    """Write a complete UTF-8 file; return a brief receipt, not source. For existing files, read first and copy sha256 exactly."""

    path: str = Field(min_length=1)
    content: str
    expected_sha256: str | None = Field(
        default=None,
        min_length=64,
        max_length=64,
        description="For existing files, copy the sha256 returned by read for this file/version; never guess it",
    )


class Replacement(Arguments):
    old: str = Field(min_length=1)
    new: str


class Edit(Arguments):
    """Atomically apply exact, unique, non-overlapping replacements to the read version; return a diff."""

    path: str = Field(min_length=1)
    expected_sha256: str = Field(min_length=64, max_length=64, description="SHA-256 returned by read")
    replacements: list[Replacement] = Field(min_length=1)


@dataclass(frozen=True)
class Tool:
    parameters: type[Arguments]
    handler: Callable


def tool_schemas(tools):
    return [
        {
            "type": "function",
            "function": {
                "name": name,
                "description": tool.parameters.__doc__,
                "parameters": tool.parameters.model_json_schema(),
            },
        }
        for name, tool in tools.items()
    ]

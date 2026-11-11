"""The local tool protocol: schemas and execution validation share these models."""

from pydantic import BaseModel, ConfigDict, Field


class Arguments(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Bash(Arguments):
    command: str = Field(min_length=1)
    timeout: float = Field(default=300, gt=0)


class Read(Arguments):
    path: str = Field(min_length=1)
    offset: int = Field(default=1, ge=1, description="First line, one-based")
    limit: int = Field(default=200, ge=1, le=2000)


class Write(Arguments):
    path: str = Field(min_length=1)
    content: str
    expected_sha256: str | None = Field(
        default=None, description="Required to overwrite an existing file; use read first"
    )


class Replacement(Arguments):
    old: str = Field(min_length=1)
    new: str


class Edit(Arguments):
    path: str = Field(min_length=1)
    expected_sha256: str = Field(min_length=64, max_length=64, description="SHA-256 returned by read")
    replacements: list[Replacement] = Field(min_length=1)


TOOLS = {
    "bash": (Bash, "Run a synchronous noninteractive Bash command with pipefail. Separate checks into separate calls."),
    "read": (Read, "Read UTF-8 source lines, returning a SHA-256 for safe edits."),
    "write": (
        Write,
        "Atomically write a complete UTF-8 file; create missing parents. Existing files require their current SHA-256.",
    ),
    "edit": (Edit, "Atomically apply exact, unique, non-overlapping replacements to the read version; return a diff."),
}


def tool_schemas():
    return [
        {
            "type": "function",
            "function": {"name": name, "description": description, "parameters": arguments.model_json_schema()},
        }
        for name, (arguments, description) in TOOLS.items()
    ]


def validate_arguments(name, arguments):
    if name not in TOOLS:
        raise ValueError(f"Unknown tool {name!r}; choose from {', '.join(TOOLS)}")
    return TOOLS[name][0].model_validate(arguments).model_dump()

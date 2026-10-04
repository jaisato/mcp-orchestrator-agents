from typing import Any, Literal

from pydantic import BaseModel, Field


class TaskRequest(BaseModel):
    tool: Literal["doc_search", "code_runner"]
    input: dict[str, Any] = Field(default_factory=dict)
    tenant: str = "demo"

class ToolResult(BaseModel):
    status: str
    data: dict[str, Any]

class TaskResponse(BaseModel):
    status: str
    routed_to: str
    adapter: str
    output: dict[str, Any]

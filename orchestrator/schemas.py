from typing import Any, Literal

from pydantic import BaseModel, Field


class TaskRequest(BaseModel):
    tool: Literal["doc_search", "code_runner"]
    input: dict[str, Any] = Field(default_factory=dict)
    # Va como atributo de span y se reenvía a la tool: sin límite, cualquier
    # cadena (megas, saltos de línea) acababa en las trazas del collector.
    tenant: str = Field("demo", min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.-]+$")

class ToolResult(BaseModel):
    status: str
    data: dict[str, Any]

class TaskResponse(BaseModel):
    status: str
    routed_to: str
    adapter: str
    output: dict[str, Any]

from fastapi import FastAPI, HTTPException
from mcp.server.fastmcp import FastMCP
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from pydantic import BaseModel

app = FastAPI(title="MCP Tool - code_runner")
FastAPIInstrumentor.instrument_app(app)
mcp = FastMCP("code_runner")
class Invoke(BaseModel):
    tool: str
    input: dict
    tenant: str = "demo"

@app.get("/mcp/manifest")
def manifest():
    return {"name":"code_runner","description":"Ejecutor controlado de snippets Python demo","guardrails":["no imports","no IO","timeout simulated"]}

@app.post("/mcp/invoke")
def invoke(req: Invoke):
    code = str(req.input.get("code", ""))
    if "import" in code or "open(" in code or "__" in code:
        raise HTTPException(400, "Código bloqueado por guardrails")
    if code.strip() == "1+1":
        result = 2
    elif "sum(" in code:
        result = "simulated_sum_result"
    else:
        result = f"dry_run_ok:{code[:80]}"
    return {"status":"ok", "data":{"code": code, "stdout": str(result), "safety":"sandbox-mock"}}


@mcp.tool(name="code_runner", description="Ejecutor controlado de snippets Python demo")
def code_runner_tool(code: str, tenant: str = "demo") -> dict:
    return invoke(Invoke(tool="code_runner", input={"code": code}, tenant=tenant))


if __name__ == "__main__":
    mcp.run(transport="stdio")

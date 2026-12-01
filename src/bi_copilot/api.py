"""HTTP API for the copilot.

    GET  /health      -> is the service up?           (no key, no database, for Docker)
    GET  /health/db   -> can it reach SQL Server?
    POST /ask         -> question in, answer + SQL + rows + chart out

Run locally:  uv run uvicorn bi_copilot.api:app --reload
Docs:         http://127.0.0.1:8000/docs
"""

import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any

import anthropic
from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.security import APIKeyHeader
from pydantic import BaseModel, Field

from bi_copilot import __version__
from bi_copilot.agent.graph import build_agent
from bi_copilot.charts import ChartSpec, choose_chart
from bi_copilot.config import Settings, get_settings
from bi_copilot.executor import run_query


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Build the agent ONCE at start-up: loading the semantic layer and the client is not free."""
    if not hasattr(app.state, "agent"):          # tests put a fake agent here first
        from bi_copilot.llm import ClaudeLLM
        settings = get_settings()
        llm = ClaudeLLM()
        app.state.agent = build_agent(llm, run_query, max_attempts=settings.max_attempts)
        app.state.model = llm.model
    yield


app = FastAPI(
    title="TN Crime BI Copilot",
    version=__version__,
    description="Ask questions in plain English about Tamil Nadu crime statistics (2019-2023).",
    lifespan=lifespan,
)


# --- Optional API key -----------------------------------------------------------------------
_api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def require_api_key(
    api_key: Annotated[str | None, Depends(_api_key_header)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """If API_KEY is set in the environment, every /ask call must send it. Each question costs
    money, so a public deployment must not be open to anyone."""
    if settings.api_key is None:
        return
    if api_key is None or not secrets.compare_digest(api_key, settings.api_key.get_secret_value()):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            detail="Invalid or missing API key")


# --- Request and response shapes --------------------------------------------------------------
class AskRequest(BaseModel):
    question: str = Field(min_length=3, max_length=500,
                          examples=["Which district had the most thefts in 2023?"])


class AskResponse(BaseModel):
    question: str
    status: str = Field(description="answered | cannot_answer | failed")
    answer: str
    caveats: list[str]
    sql: str | None = None
    explanation: str | None = None
    assumptions: list[str] = []
    columns: list[str] = []
    rows: list[list[Any]] = []
    truncated: bool = False
    chart: ChartSpec | None = None
    attempts: int = 0
    model: str | None = None


# --- Endpoints --------------------------------------------------------------------------------
@app.get("/health", tags=["Health"])
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db", tags=["Health"])
def health_db() -> dict[str, str]:
    result = run_query("SELECT COUNT(*) AS years FROM dw.dim_year")
    if result.error:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail=result.error)
    return {"status": "ok", "years_loaded": str(result.rows[0][0])}


@app.post("/ask", response_model=AskResponse, tags=["Copilot"],
          dependencies=[Depends(require_api_key)])
def ask(body: AskRequest, request: Request) -> AskResponse:
    agent = request.app.state.agent
    try:
        state = agent.invoke({"question": body.question.strip()})
    except anthropic.AuthenticationError as e:
        # Our configuration problem, not the user's: say so without leaking details
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="The AI service is not configured correctly.") from e

    columns = state.get("columns", [])
    rows = state.get("rows", [])
    # Errors are kept in the server's state for debugging, but users see plain caveats only
    caveats = state.get("caveats", []) if state.get("status") != "failed" else []
    return AskResponse(
        question=body.question,
        status=state.get("status", "failed"),
        answer=state.get("answer", ""),
        caveats=caveats,
        sql=state.get("sql"),
        explanation=state.get("explanation"),
        assumptions=state.get("assumptions", []),
        columns=columns,
        rows=[list(r) for r in rows],
        truncated=state.get("truncated", False),
        chart=choose_chart(columns, rows) if state.get("status") == "answered" else None,
        attempts=state.get("attempts", 0),
        model=getattr(request.app.state, "model", None),
    )

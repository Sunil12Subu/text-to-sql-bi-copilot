"""The agent as a LangGraph state machine.

    retrieve -> generate -> guard --ok--> execute --ok--> answer -> END
                   ^          |               |
                   |        fail            error
                   +----------+---------------+   (until max_attempts, then -> give_up)

Each box is a "node": a plain function that reads the shared state and returns the fields it
changes. Arrows with conditions are "conditional edges". LangGraph runs the loop for us and
makes every step visible, which matters when we debug why a question failed.
"""

from collections.abc import Callable
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph

from bi_copilot.agent import prompts
from bi_copilot.executor import QueryResult
from bi_copilot.llm import LLM, Answer, LLMError, SqlDraft
from bi_copilot.semantic import SemanticLayer
from bi_copilot.sql_guard import check_sql


class AgentState(TypedDict, total=False):
    question: str
    context: str                # retrieved semantic knowledge
    kpi_ids: list[str]
    attempts: int               # how many SQL drafts so far
    draft_sql: str              # SQL as written by the model
    sql: str                    # SQL after the guard (what actually ran)
    explanation: str
    assumptions: list[str]
    can_answer: bool
    error: str | None           # last guard or database error (fed back to the model)
    fatal: bool                 # True = infrastructure problem: stop, do not ask the model again
    errors: list[str]           # every error, for debugging and the benchmark
    columns: list[str]
    rows: list[tuple]
    truncated: bool
    answer: str
    caveats: list[str]
    status: str                 # answered | cannot_answer | failed


def build_agent(llm: LLM, run_query: Callable[[str], QueryResult],
                semantic: SemanticLayer | None = None, max_attempts: int = 3,
                explain: bool = True):
    """Build the agent. explain=False skips the final "answer in words" step: the benchmark
    only needs the query result, and skipping it roughly halves the cost per question."""
    semantic = semantic or SemanticLayer()

    def retrieve(state: AgentState) -> dict[str, Any]:
        found = semantic.retrieve(state["question"])
        return {"context": found.context, "kpi_ids": found.kpi_ids, "attempts": 0, "errors": []}

    def generate(state: AgentState) -> dict[str, Any]:
        if state.get("error"):
            prompt = prompts.retry_prompt(state["question"], state["context"],
                                          state.get("draft_sql", ""), state["error"])
        else:
            prompt = prompts.sql_prompt(state["question"], state["context"])
        try:
            draft = llm.ask(prompts.SQL_SYSTEM, prompt, SqlDraft)
        except LLMError as e:
            # A failed or cut-off model reply counts as a failed attempt, not a crash
            reason = f"Model: {e}"
            return {"attempts": state["attempts"] + 1, "error": reason,
                    "errors": [*state["errors"], reason], "draft_sql": "", "can_answer": True}
        return {
            "attempts": state["attempts"] + 1,
            "draft_sql": draft.sql,
            "explanation": draft.explanation,
            "assumptions": draft.assumptions,
            "can_answer": draft.can_answer,
            "error": None,
        }

    def guard(state: AgentState) -> dict[str, Any]:
        result = check_sql(state["draft_sql"])
        if result.ok:
            return {"sql": result.sql}
        reason = f"SQL guard: {result.reason}"
        return {"error": reason, "errors": [*state["errors"], reason]}

    def execute(state: AgentState) -> dict[str, Any]:
        result = run_query(state["sql"])
        if result.error:
            reason = f"Database: {result.error}"
            return {"error": reason, "errors": [*state["errors"], reason],
                    "fatal": not result.retryable}
        return {"columns": result.columns, "rows": result.rows, "truncated": result.truncated}

    def answer(state: AgentState) -> dict[str, Any]:
        prompt = prompts.answer_prompt(
            state["question"], state["context"], state["explanation"], state["assumptions"],
            state["columns"], state["rows"], state["truncated"])
        try:
            reply = llm.ask(prompts.ANSWER_SYSTEM, prompt, Answer)
        except LLMError:
            # The numbers are already there; fall back to the query's own explanation
            return {"answer": state["explanation"], "caveats": [], "status": "answered"}
        return {"answer": reply.answer, "caveats": reply.caveats, "status": "answered"}

    def done(state: AgentState) -> dict[str, Any]:
        return {"status": "answered"}

    def cannot_answer(state: AgentState) -> dict[str, Any]:
        return {"answer": state["explanation"], "caveats": [], "status": "cannot_answer"}

    def give_up(state: AgentState) -> dict[str, Any]:
        if state.get("fatal"):
            message = "The question could not be answered because of a system problem."
        else:
            message = "Sorry, I could not write a working query for this question."
        return {"answer": message, "caveats": state["errors"], "status": "failed"}

    # --- Routing decisions (conditional edges) ---
    def after_generate(state: AgentState) -> str:
        if state.get("error"):                  # the model call itself failed
            return "retry" if state["attempts"] < max_attempts else "give_up"
        return "guard" if state["can_answer"] else "cannot_answer"

    def after_check(state: AgentState) -> str:
        """Used after guard AND after execute: go on, retry, or give up."""
        if not state.get("error"):
            return "ok"
        if state.get("fatal"):
            return "give_up"          # e.g. database down: rewriting the SQL cannot help
        return "retry" if state["attempts"] < max_attempts else "give_up"

    graph = StateGraph(AgentState)
    for name, fn in [("retrieve", retrieve), ("generate", generate), ("guard", guard),
                     ("execute", execute), ("answer", answer), ("done", done),
                     ("cannot_answer", cannot_answer), ("give_up", give_up)]:
        graph.add_node(name, fn)

    graph.add_edge(START, "retrieve")
    graph.add_edge("retrieve", "generate")
    graph.add_conditional_edges("generate", after_generate,
                                {"guard": "guard", "cannot_answer": "cannot_answer",
                                 "retry": "generate", "give_up": "give_up"})
    graph.add_conditional_edges("guard", after_check,
                                {"ok": "execute", "retry": "generate", "give_up": "give_up"})
    graph.add_conditional_edges("execute", after_check,
                                {"ok": "answer" if explain else "done",
                                 "retry": "generate", "give_up": "give_up"})
    for final in ("answer", "done", "cannot_answer", "give_up"):
        graph.add_edge(final, END)
    return graph.compile()

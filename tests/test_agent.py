"""Agent tests with a FAKE LLM and a FAKE database: no API calls, no cost, same result every run.

They test OUR logic - routing, the retry loop, the guard, giving up - not Claude's SQL skills.
(Claude's SQL skills are measured separately by the benchmark in eval/.)
"""

from bi_copilot.agent.graph import build_agent
from bi_copilot.executor import QueryResult
from bi_copilot.llm import Answer, LLMError, SqlDraft

GOOD_SQL = "SELECT year_key, SUM(incidence) AS cases FROM dw.fact_ipc_crime GROUP BY year_key"


class FakeLLM:
    """Returns pre-written replies in order, and remembers every prompt it was given."""

    def __init__(self, drafts: list[SqlDraft]):
        self.drafts = list(drafts)
        self.prompts: list[str] = []

    def ask(self, system, prompt, schema):
        self.prompts.append(prompt)
        if schema is Answer:
            return Answer(answer="There were 100 cases.", caveats=[])
        return self.drafts.pop(0)


def draft(sql: str, can_answer: bool = True) -> SqlDraft:
    return SqlDraft(can_answer=can_answer, sql=sql, explanation="Counts cases.", assumptions=[])


def ok_db(sql: str) -> QueryResult:
    return QueryResult(columns=["year_key", "cases"], rows=[(2023, 100)])


def test_happy_path():
    llm = FakeLLM([draft(GOOD_SQL)])
    state = build_agent(llm, ok_db).invoke({"question": "Cases per year?"})
    assert state["status"] == "answered"
    assert state["attempts"] == 1
    assert state["rows"] == [(2023, 100)]


def test_guard_rejection_is_fed_back_and_corrected():
    llm = FakeLLM([draft("DROP TABLE dw.dim_year"), draft(GOOD_SQL)])
    state = build_agent(llm, ok_db).invoke({"question": "Cases per year?"})
    assert state["status"] == "answered"
    assert state["attempts"] == 2
    assert "SQL guard" in state["errors"][0]
    assert "Only SELECT" in llm.prompts[1]          # the model saw why it failed


def test_database_error_is_fed_back_and_corrected():
    calls = []

    def flaky_db(sql: str) -> QueryResult:
        calls.append(sql)
        if len(calls) == 1:
            return QueryResult(error="Invalid column name 'cases_count'.")
        return ok_db(sql)

    llm = FakeLLM([draft(GOOD_SQL), draft(GOOD_SQL)])
    state = build_agent(llm, flaky_db).invoke({"question": "Cases per year?"})
    assert state["status"] == "answered"
    assert "Invalid column name" in llm.prompts[1]


def test_gives_up_after_max_attempts():
    llm = FakeLLM([draft("DELETE FROM dw.dim_year")] * 3)
    state = build_agent(llm, ok_db, max_attempts=3).invoke({"question": "Cases?"})
    assert state["status"] == "failed"
    assert state["attempts"] == 3
    assert len(state["errors"]) == 3


def test_unanswerable_question_skips_the_database():
    def must_not_run(sql: str) -> QueryResult:
        raise AssertionError("database should not be called")

    llm = FakeLLM([SqlDraft(can_answer=False, sql="", assumptions=[],
                            explanation="Monthly figures are not in the data.")])
    state = build_agent(llm, must_not_run).invoke({"question": "Thefts in March 2023?"})
    assert state["status"] == "cannot_answer"
    assert "Monthly" in state["answer"]


def test_retrieval_context_reaches_the_model():
    llm = FakeLLM([draft(GOOD_SQL)])
    build_agent(llm, ok_db).invoke({"question": "How many motor vehicle thefts in 2023?"})
    assert "motor_vehicle_theft" in llm.prompts[0]
    assert "no_double_counting" in llm.prompts[0]


def test_infrastructure_error_stops_without_asking_the_model_again():
    """Database down is not the model's fault: no retries, no wasted API calls."""
    def database_down(sql: str) -> QueryResult:
        return QueryResult(error="Cannot connect to the database.", retryable=False)

    llm = FakeLLM([draft(GOOD_SQL), draft(GOOD_SQL), draft(GOOD_SQL)])
    state = build_agent(llm, database_down).invoke({"question": "Cases per year?"})
    assert state["status"] == "failed"
    assert state["attempts"] == 1
    assert len(llm.prompts) == 1                    # Claude was asked only once
    assert "system problem" in state["answer"]


def test_explain_false_skips_the_answer_step():
    llm = FakeLLM([draft(GOOD_SQL)])
    state = build_agent(llm, ok_db, explain=False).invoke({"question": "Cases per year?"})
    assert state["status"] == "answered"
    assert len(llm.prompts) == 1                    # SQL only, no "explain the result" call


class FlakyLLM(FakeLLM):
    """First SQL call fails like a cut-off reply; later calls work."""

    def __init__(self, drafts):
        super().__init__(drafts)
        self.failed = False

    def ask(self, system, prompt, schema):
        if schema is SqlDraft and not self.failed:
            self.failed = True
            self.prompts.append(prompt)
            raise LLMError("Reply was cut off at the token limit.")
        return super().ask(system, prompt, schema)


def test_failed_model_call_is_retried_not_crashed():
    llm = FlakyLLM([draft(GOOD_SQL)])
    state = build_agent(llm, ok_db).invoke({"question": "Cases per year?"})
    assert state["status"] == "answered"
    assert state["attempts"] == 2
    assert "cut off" in state["errors"][0]


def test_model_failing_every_time_gives_up_cleanly():
    class BrokenLLM:
        def ask(self, system, prompt, schema):
            raise LLMError("API error 529")

    state = build_agent(BrokenLLM(), ok_db, max_attempts=3).invoke({"question": "Cases?"})
    assert state["status"] == "failed"
    assert state["attempts"] == 3

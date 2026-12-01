"""API tests with a FAKE agent: no Claude, no database. They test the HTTP layer only."""

import pytest
from fastapi.testclient import TestClient

from bi_copilot.api import app
from bi_copilot.config import Settings, get_settings


class FakeAgent:
    def __init__(self, state):
        self.state = state
        self.questions = []

    def invoke(self, inputs):
        self.questions.append(inputs["question"])
        return self.state


ANSWERED = {
    "status": "answered",
    "answer": "Chennai had the most thefts.",
    "caveats": [],
    "sql": "SELECT ...",
    "explanation": "Ranks districts.",
    "assumptions": [],
    "columns": ["revenue_district", "cases"],
    "rows": [("Chennai", 3333), ("Madurai", 1101)],
    "truncated": False,
    "attempts": 1,
}


def settings(api_key=None):
    return Settings(copilot_db_password="unused", api_key=api_key)


@pytest.fixture
def client():
    app.state.agent = FakeAgent(ANSWERED)
    app.state.model = "fake-model"
    app.dependency_overrides[get_settings] = settings
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
    del app.state.agent


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_ask_returns_answer_rows_and_chart(client):
    body = client.post("/ask", json={"question": "Top theft districts?"}).json()
    assert body["status"] == "answered"
    assert body["rows"] == [["Chennai", 3333], ["Madurai", 1101]]
    assert body["chart"] == {
        "kind": "bar",
        "x": "revenue_district",
        "y": "cases",
        "title": "Cases by revenue district",
    }
    assert body["model"] == "fake-model"


def test_question_is_validated(client):
    assert client.post("/ask", json={"question": "a"}).status_code == 422
    assert client.post("/ask", json={"question": "x" * 501}).status_code == 422


def test_failed_answer_does_not_leak_internal_errors(client):
    app.state.agent = FakeAgent(
        {
            "status": "failed",
            "answer": "Sorry.",
            "caveats": ["Database: Invalid column name 'x'"],
            "attempts": 3,
        }
    )
    body = client.post("/ask", json={"question": "Something odd?"}).json()
    assert body["status"] == "failed"
    assert body["caveats"] == []
    assert body["chart"] is None


def test_api_key_required_when_configured(client):
    app.dependency_overrides[get_settings] = lambda: settings(api_key="secret-key")
    assert client.post("/ask", json={"question": "Thefts?"}).status_code == 401
    ok = client.post("/ask", json={"question": "Thefts?"}, headers={"X-API-Key": "secret-key"})
    assert ok.status_code == 200


def test_blank_api_key_means_no_key(monkeypatch):
    """docker-compose passes API_KEY="" when none is set: that must NOT become a required key."""
    monkeypatch.setenv("API_KEY", "")
    assert Settings(_env_file=None, copilot_db_password="unused").api_key is None

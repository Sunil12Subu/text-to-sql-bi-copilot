"""The UI client turns every HTTP failure into a plain sentence. A fake session stands in for
the network, so these tests need neither the API nor Streamlit."""

import pytest
import requests

from bi_copilot.client import ApiError, CopilotClient


class FakeResponse:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body
        self.ok = status_code < 400

    def json(self):
        return self._body


class FakeSession:
    def __init__(self, response=None, error=None):
        self.headers = {}
        self.response, self.error = response, error
        self.calls = []

    def request(self, method, url, timeout, **kwargs):
        self.calls.append((method, url, kwargs))
        if self.error:
            raise self.error
        return self.response


def client_with(response=None, error=None, api_key=None):
    session = FakeSession(response, error)
    return CopilotClient("http://api:8000/", api_key=api_key, session=session), session


def test_ask_posts_the_question_and_returns_json():
    client, session = client_with(FakeResponse(200, {"status": "answered"}))
    assert client.ask("Total IPC crimes?") == {"status": "answered"}
    assert session.calls == [
        ("POST", "http://api:8000/ask", {"json": {"question": "Total IPC crimes?"}})
    ]


def test_api_key_is_sent_as_a_header():
    _, session = client_with(FakeResponse(200, {}), api_key="secret")
    assert session.headers["X-API-Key"] == "secret"


@pytest.mark.parametrize(
    ("response", "error", "message"),
    [
        (None, requests.ConnectionError(), "Cannot reach the API"),
        (None, requests.Timeout(), "took too long"),
        (FakeResponse(401, {"detail": "Invalid or missing API key."}), None, "rejected the key"),
        (FakeResponse(422, {"detail": [{"msg": "too short"}]}), None, "between 3 and 500"),
        (
            FakeResponse(503, {"detail": "The AI service is not configured correctly."}),
            None,
            "not configured correctly",
        ),
    ],
)
def test_failures_become_plain_sentences(response, error, message):
    client, _ = client_with(response, error)
    with pytest.raises(ApiError, match=message):
        client.ask("Total IPC crimes?")


def test_database_check_is_true_or_false_never_an_exception():
    assert client_with(FakeResponse(200, {"status": "ok"}))[0].database_ok() is True
    assert client_with(FakeResponse(503, {"detail": "down"}))[0].database_ok() is False
    assert client_with(error=requests.ConnectionError())[0].database_ok() is False

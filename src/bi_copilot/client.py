"""A small HTTP client for the copilot API, used by the Streamlit UI.

Why a separate module? The UI should only DRAW things. Talking to the API (URLs, headers,
timeouts, turning HTTP errors into plain sentences) lives here, where it can be tested without
starting Streamlit or the API.
"""

from typing import Any

import requests
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class UISettings(BaseSettings):
    """Only what the UI needs. It never sees the database or Claude keys."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    copilot_api_url: str = "http://127.0.0.1:8000"
    api_key: SecretStr | None = None          # same value as the API's API_KEY, if one is set


class ApiError(Exception):
    """Something went wrong talking to the API. The message is safe to show to the user."""


class CopilotClient:
    def __init__(self, base_url: str, api_key: str | None = None, timeout: float = 120,
                 session: requests.Session | None = None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout                 # Claude + SQL Server can take a while
        self.session = session or requests.Session()
        if api_key:
            self.session.headers["X-API-Key"] = api_key

    def ask(self, question: str) -> dict[str, Any]:
        return self._request("POST", "/ask", json={"question": question})

    def database_ok(self) -> bool:
        try:
            self._request("GET", "/health/db", timeout=10)
            return True
        except ApiError:
            return False

    def _request(self, method: str, path: str, timeout: float | None = None, **kwargs) -> dict:
        try:
            response = self.session.request(method, self.base_url + path,
                                            timeout=timeout or self.timeout, **kwargs)
        except requests.ConnectionError as exc:
            raise ApiError(f"Cannot reach the API at {self.base_url}. Is uvicorn running?") from exc
        except requests.Timeout as exc:
            raise ApiError("The API took too long to answer. Please try again.") from exc

        if response.status_code == 401:
            raise ApiError("The API rejected the key. Check API_KEY in your .env file.")
        if response.status_code == 422:
            raise ApiError("Please ask a question between 3 and 500 characters.")
        if not response.ok:
            fallback = f"The API returned an error ({response.status_code})."
            raise ApiError(_detail(response) or fallback)
        return response.json()


def _detail(response: requests.Response) -> str | None:
    """FastAPI puts its error message in {"detail": "..."}; use it if it is a plain sentence."""
    try:
        detail = response.json().get("detail")
    except ValueError:
        return None
    return detail if isinstance(detail, str) else None

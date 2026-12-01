"""Smoke test for the Streamlit page with AppTest. The API URL points at a closed port, so
the sidebar always shows the 'cannot reach' error, whatever is running on this machine."""

from streamlit.testing.v1 import AppTest

ANSWER = {
    "answer": "Cases rose from 168,116 to 203,804.",
    "caveats": ["Registered cases only."],
    "sql": "SELECT year_key, SUM(incidence) FROM dw.fact_ipc_crime GROUP BY year_key",
    "explanation": "Sums cases per year.",
    "assumptions": ["Uses the grand-total row."],
    "columns": ["year_key", "ipc_cases"],
    "rows": [[2019, 168116], [2023, 203804]],
    "truncated": False,
    "chart": {"kind": "line", "x": "year_key", "y": "ipc_cases", "title": "IPC cases by year"},
    "attempts": 1,
    "model": "fake",
}


def test_page_draws_a_saved_answer(monkeypatch):
    monkeypatch.setenv("COPILOT_API_URL", "http://127.0.0.1:9")  # port 9: nothing listens
    app = AppTest.from_file("../ui/app.py", default_timeout=30)
    app.session_state.messages = [
        {"role": "user", "content": "Total IPC crimes per year?"},
        {"role": "assistant", "content": ANSWER},
    ]
    app.run()

    assert not app.exception
    assert "168,116" in app.markdown[1].value
    assert app.info[0].value.endswith("- Registered cases only.")
    assert len(app.dataframe) == 1
    assert app.code[0].value.startswith("SELECT year_key")
    assert app.sidebar.error  # API unreachable: shown, not crashed

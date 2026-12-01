"""Streamlit chat UI for the TN Crime BI Copilot.

Run (with the API already running):   uv run streamlit run ui/app.py

The UI is deliberately "thin": it sends the question to the API and draws what comes back.
All the intelligence (SQL generation, safety checks, the chart choice) lives behind the API,
so the same answers are available to any other client, not just this page.
"""

import altair as alt
import pandas as pd
import streamlit as st

from bi_copilot.client import ApiError, CopilotClient, UISettings

EXAMPLES = [
    "Show total IPC crimes for each year",
    "Which 5 revenue districts had the highest IPC crime rate per lakh people in 2023?",
    "How did murder cases change from 2022 to 2023?",
    "Break down offences against property in 2023 by crime type",
]

st.set_page_config(page_title="TN Crime BI Copilot", page_icon="📊", layout="wide")


# ---------------------------------------------------------------- set-up (runs once per session)
@st.cache_resource
def get_client() -> CopilotClient:
    """One client for the whole app. cache_resource stops Streamlit rebuilding it on every click."""
    settings = UISettings()
    key = settings.api_key.get_secret_value() if settings.api_key else None
    return CopilotClient(settings.copilot_api_url, api_key=key)


if "messages" not in st.session_state:
    st.session_state.messages = []   # chat history: {"role": "user"|"assistant", "content": ...}


# ---------------------------------------------------------------- drawing helpers
def build_chart(spec: dict, df: pd.DataFrame) -> alt.Chart:
    """Turn the API's chart spec into an Altair chart. sort=None keeps the SQL's order, so a
    'top 5' ranking is drawn in rank order instead of alphabetically."""
    x, y = spec["x"], spec["y"]
    if spec["kind"] == "line":
        chart = alt.Chart(df).mark_line(point=True).encode(
            x=alt.X(f"{x}:O", title=None),                    # :O = years as labels, not 2,019.5
            y=alt.Y(f"{y}:Q", title=None),
            tooltip=[x, alt.Tooltip(y, format=",")],
        )
    else:
        chart = alt.Chart(df).mark_bar().encode(
            x=alt.X(f"{y}:Q", title=None),
            y=alt.Y(f"{x}:N", sort=None, title=None),          # horizontal bars: long names fit
            tooltip=[x, alt.Tooltip(y, format=",")],
        )
    return chart.properties(title=spec["title"], height=320)


def show_answer(result: dict) -> None:
    """Draw one assistant reply: answer, caveats, chart, table and the 'show SQL' expander."""
    st.markdown(result["answer"])

    if result.get("caveats"):
        st.info("**Read with care:**\n" + "\n".join(f"- {c}" for c in result["caveats"]))

    if result.get("rows"):
        df = pd.DataFrame(result["rows"], columns=result["columns"])
        if result.get("chart"):
            st.altair_chart(build_chart(result["chart"], df), width="stretch")
        st.dataframe(df, hide_index=True, width="stretch")
        if result.get("truncated"):
            st.caption("Only the first rows are shown. Ask a narrower question to see all of them.")

    if result.get("sql"):
        with st.expander("Show SQL and assumptions"):
            st.code(result["sql"], language="sql")
            if result.get("explanation"):
                st.markdown(f"**What it does:** {result['explanation']}")
            for assumption in result.get("assumptions", []):
                st.markdown(f"- {assumption}")

    st.caption(f"{result.get('model', '')} · attempts: {result.get('attempts', 0)}")


# ---------------------------------------------------------------- sidebar
client = get_client()
with st.sidebar:
    st.header("TN Crime BI Copilot")
    st.write("Ask questions in plain English about Tamil Nadu police crime statistics, "
             "2019–2023 (SCRB Crime Review).")
    if client.database_ok():
        st.success("API and database are up")
    else:
        st.error(f"Cannot reach the API or database at {client.base_url}")

    st.subheader("Try an example")
    for example in EXAMPLES:
        if st.button(example, width="stretch"):
            st.session_state.pending = example                 # handled below, like a typed one

    if st.button("Clear chat", type="secondary"):
        st.session_state.messages = []
        st.rerun()

    st.caption("Registered cases (FIRs), not the true level of crime. "
               "Source: Tamil Nadu SCRB via data.opencity.in.")


# ---------------------------------------------------------------- chat
st.title("Ask the crime data")

for message in st.session_state.messages:                      # redraw the history
    with st.chat_message(message["role"]):
        if message["role"] == "user":
            st.markdown(message["content"])
        elif isinstance(message["content"], dict):
            show_answer(message["content"])
        else:
            st.error(message["content"])                       # an earlier error message

typed = st.chat_input("e.g. Which district had the most murders in 2023?", max_chars=500)
question = typed or st.session_state.pop("pending", None)

if question:
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    with st.chat_message("assistant"):
        try:
            with st.spinner("Writing SQL and querying the warehouse…"):
                result = client.ask(question)
            show_answer(result)
            st.session_state.messages.append({"role": "assistant", "content": result})
        except ApiError as exc:
            st.error(str(exc))
            st.session_state.messages.append({"role": "assistant", "content": str(exc)})

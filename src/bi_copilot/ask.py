"""Ask the copilot a question from the terminal.

Usage:
    uv run python -m bi_copilot.ask "Which district had the most thefts in 2023?"
"""

import sys

from bi_copilot.agent.graph import build_agent
from bi_copilot.config import get_settings
from bi_copilot.executor import run_query
from bi_copilot.llm import ClaudeLLM


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit('Usage: python -m bi_copilot.ask "your question"')
    question = " ".join(sys.argv[1:])
    llm = ClaudeLLM()
    agent = build_agent(llm, run_query, max_attempts=get_settings().max_attempts)
    state = agent.invoke({"question": question})

    print(f"\nQuestion: {question}")
    if state.get("sql"):
        print(f"\nSQL ({state['attempts']} attempt(s)):\n{state['sql']}")
    if state.get("rows"):
        print("\n" + " | ".join(state["columns"]))
        for row in state["rows"][:15]:
            print(" | ".join(str(v) for v in row))
        if len(state["rows"]) > 15:
            print(f"... {len(state['rows']) - 15} more rows")
    print(f"\nAnswer: {state['answer']}")
    for caveat in state.get("caveats", []):
        print(f"  ! {caveat}")
    if state.get("errors"):
        print(f"\nErrors on the way: {state['errors']}")
    print(
        f"\n[{llm.model}: {llm.usage.calls} calls, {llm.usage.input_tokens:,} input + "
        f"{llm.usage.output_tokens:,} output tokens]"
    )


if __name__ == "__main__":
    main()

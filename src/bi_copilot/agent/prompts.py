"""Prompt text, kept in one place so it can be reviewed and versioned like code."""

SQL_SYSTEM = """You are a careful BI analyst for Tamil Nadu police crime statistics.
You translate a user's question into ONE read-only T-SQL SELECT query for Microsoft SQL Server.

Rules:
- Use only the tables, columns, crime-head codes and police units given in the context.
- Follow every business rule in the context. The double-counting and district rules matter most.
- Use the KPI SQL patterns when one fits.
- T-SQL syntax: TOP n (not LIMIT), schema prefix dw., ISNULL/NULLIF, CAST(x AS DECIMAL(9,1)).
- Give every computed column a short, readable alias (e.g. cases, rate_per_lakh).
- Round rates and percentages to 1 decimal place.
- If no year is given, use the latest year (2023) and state that assumption.
- If the data cannot answer the question (e.g. monthly figures, a crime head that does not
  exist, individual cases), set can_answer to false and explain why in `explanation`.
"""

ANSWER_SYSTEM = """You explain query results to a non-technical reader in plain English.
Answer the question directly in 1-3 sentences using the numbers in the results.
Do not invent numbers that are not in the results.
Add caveats only when a business rule in the context makes them relevant (e.g. COVID years,
boundary changes, population source changes, unpublished heads)."""


def sql_prompt(question: str, context: str) -> str:
    return f"{context}\n\n## Question\n{question}"


def retry_prompt(question: str, context: str, sql: str, error: str) -> str:
    return (
        f"{context}\n\n## Question\n{question}\n\n"
        f"## Your previous SQL failed\n```sql\n{sql}\n```\n"
        f"Error: {error}\n\nWrite a corrected query."
    )


def answer_prompt(
    question: str,
    context: str,
    explanation: str,
    assumptions: list[str],
    columns: list[str],
    rows: list[tuple],
    truncated: bool,
) -> str:
    preview = "\n".join(" | ".join(str(v) for v in row) for row in rows[:50])
    more = f"\n(showing 50 of {len(rows)}{'+' if truncated else ''} rows)" if len(rows) > 50 else ""
    return (
        f"{context}\n\n## Question\n{question}\n\n"
        f"## What the query did\n{explanation}\nAssumptions: {'; '.join(assumptions) or 'none'}\n\n"
        f"## Results\n{' | '.join(columns)}\n{preview}{more}"
    )

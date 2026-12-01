# 0002: Execution accuracy with a held-out question set

Status: accepted

## Context

I needed a number that says how often the copilot is right, and it had to be one I could
defend in an interview.

## Decision

- **Compare results, not SQL.** Each question has a hand-written gold query. The copilot passes
  if its result contains the gold result: numbers rounded to 1 decimal place, text compared
  without case and spaces, extra columns allowed. Row order only matters for top-n questions,
  where a longer ranked list passes if its first n rows match.
- **Two question sets.** 50 development questions that I wrote and used while building, and 25
  held-out questions written by someone else who hadn't seen the semantic layer. The held-out
  score is the honest one.
- **Unanswerable questions count.** Questions the data cannot answer (monthly figures, police
  stations, conviction rates, other states) pass only if the copilot declines.
- **Some questions need a human.** Where there's no single right answer, the question is marked
  `manual_review` and left out of the percentage.
- Every run is saved to `eval/results/` with the SQL, rows, tokens and timing.

## Consequences

- Comparing SQL text would fail correct queries written differently; comparing results doesn't.
- The scorer itself has tests. It had a bug (it failed correct ranked answers that returned a
  longer list), which the tests now cover.
- 75 questions is a small sample. The scores show the approach works on this schema; they are
  not a guarantee for every question.

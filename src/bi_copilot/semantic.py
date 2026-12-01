"""Schema-aware retrieval: pick the context the model needs for one question.

Always included (small, and needed for every question):
    table descriptions, business rules, police units
Retrieved by relevance (too many to send every time):
    KPI definitions (top 4) and crime heads (top 12 + their parents)

Relevance is a simple keyword score weighted by rarity (the idea behind BM25 / TF-IDF):
a word that appears in few crime heads ("snatching") counts more than a common one ("crime").
"""

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import yaml

SEMANTIC_DIR = Path("warehouse/semantic")
MAPPINGS_DIR = Path("etl/mappings")
STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "in",
    "on",
    "for",
    "to",
    "and",
    "or",
    "by",
    "with",
    "what",
    "which",
    "how",
    "many",
    "much",
    "is",
    "are",
    "was",
    "were",
    "show",
    "me",
    "give",
    "list",
    "tell",
    "per",
    "from",
    "between",
    "did",
    "do",
    "does",
    "has",
    "have",
    "total",
    "crime",
    "crimes",
    "cases",
    "number",
    "year",
    "years",
    "district",
    "districts",
    "tamil",
    "nadu",
    "tn",
    "sec",
    "ipc",
}


def tokens(text: str) -> list[str]:
    """Lowercase words, with a very light plural fix (thefts -> theft, murders -> murder)."""
    words = re.findall(r"[a-z0-9]+", text.lower())
    out = []
    for w in words:
        if len(w) > 4 and w.endswith("ies"):
            w = w[:-3] + "y"
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        if w not in STOPWORDS:
            out.append(w)
    return out


@dataclass
class Retrieved:
    context: str  # text block given to the model
    kpi_ids: list[str] = field(default_factory=list)
    crime_head_codes: list[str] = field(default_factory=list)


class SemanticLayer:
    def __init__(self, semantic_dir: Path = SEMANTIC_DIR, mappings_dir: Path = MAPPINGS_DIR):
        def load(path: Path):
            return yaml.safe_load(path.read_text(encoding="utf-8"))

        self.schema = load(semantic_dir / "schema.yaml")
        self.kpis = load(semantic_dir / "kpis.yaml")["kpis"]
        self.heads = load(mappings_dir / "crime_heads.yaml")["crime_heads"]
        self.units = load(mappings_dir / "police_units.yaml")["police_units"]
        self.head_by_code = {h["code"]: h for h in self.heads}

        # Pre-compute the words of each searchable item once
        self._kpi_docs = [
            tokens(" ".join([k["name"], k["definition"], " ".join(k.get("synonyms", []))]))
            for k in self.kpis
        ]
        self._head_docs = [
            tokens(
                " ".join(
                    [
                        h["code"].replace("_", " "),
                        h["name"],
                        h["crime_group"],
                        str(h["ipc_sections"] or ""),
                    ]
                )
            )
            for h in self.heads
        ]

    @staticmethod
    def _rank(query: list[str], docs: list[list[str]]) -> list[tuple[float, int]]:
        """Score each document: sum of rarity weights of the query words it contains."""
        doc_freq = Counter(word for doc in docs for word in set(doc))
        n = len(docs)
        scores = []
        for i, doc in enumerate(docs):
            words = set(doc)
            score = sum(math.log(1 + n / doc_freq[w]) for w in set(query) if w in words)
            if score > 0:
                scores.append((score, i))
        return sorted(scores, reverse=True)

    def retrieve(self, question: str, k_kpis: int = 4, k_heads: int = 12) -> Retrieved:
        query = tokens(question)
        kpis = [self.kpis[i] for _, i in self._rank(query, self._kpi_docs)[:k_kpis]]
        codes = [self.heads[i]["code"] for _, i in self._rank(query, self._head_docs)[:k_heads]]

        # Add each head's parents (so the model sees the hierarchy) and the grand total
        for code in list(codes):
            parent = self.head_by_code[code]["parent"]
            while parent:
                if parent not in codes:
                    codes.append(parent)
                parent = self.head_by_code[parent]["parent"]
        if "total_cognizable_ipc" not in codes:
            codes.append("total_cognizable_ipc")

        return Retrieved(
            context=self._format(kpis, codes),
            kpi_ids=[k["id"] for k in kpis],
            crime_head_codes=codes,
        )

    def _format(self, kpis: list[dict], codes: list[str]) -> str:
        s = self.schema
        parts = [f"Database: {s['database']}. Dialect: {s['dialect']}", f"Source: {s['source']}"]

        parts.append("## Tables")
        for table, spec in s["tables"].items():
            cols = "\n".join(f"  - {c}: {d}" for c, d in spec["columns"].items())
            parts.append(f"### {table}\n{spec['description']}\n{cols}")

        parts.append("## Business rules (always follow)")
        parts += [f"- [{r['id']}] {r['rule']}" for r in s["rules"]]

        parts.append("## Relevant KPI definitions (follow these SQL patterns)")
        for k in kpis:
            caveat = f"\nCaveats: {k['caveats']}" if k.get("caveats") else ""
            parts.append(f"### {k['name']} ({k['id']})\n{k['definition']}{caveat}\n{k['sql']}")

        parts.append(
            "## Relevant crime heads (crime_head_code | name | parent_code | is_total)\n"
            "Use these exact codes. If none fits the question, say so instead of guessing."
        )
        for c in codes:
            h = self.head_by_code[c]
            parts.append(f"- {h['code']} | {h['name']} | {h['parent'] or '-'} | {h['is_total']}")

        parts.append("## Police units (unit_name | unit_type | revenue_district)")
        parts += [
            f"- {u['report_name']} | {u['unit_type']} | {u['revenue_district'] or '-'}"
            for u in self.units
        ]
        return "\n".join(parts)
